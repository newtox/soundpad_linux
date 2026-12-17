import json
import shutil
import subprocess
import time

TOOLS = ("pw-dump", "pw-link", "pw-cat")


def missing_tools():
    """The PipeWire tools that aren't installed."""
    return [t for t in TOOLS if not shutil.which(t)]


def dump():
    """The PipeWire graph from pw-dump, or an empty list if it can't be read."""
    try:
        r = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5)
        return json.loads(r.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def _props(obj):
    return (obj.get("info") or {}).get("props") or {}


def _int(value, default=-1):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _truthy(value):
    return value is True or str(value).lower() == "true"


def index(objects):
    """Sorts the graph objects into nodes and ports by ID, and the links.

    Returns:
        The nodes, the ports and the links' info.
    """
    nodes, ports, links = {}, {}, []
    for obj in objects:
        kind = obj.get("type", "")
        if kind.endswith(":Node"):
            nodes[obj["id"]] = obj
        elif kind.endswith(":Port"):
            ports[obj["id"]] = obj
        elif kind.endswith(":Link"):
            links.append(obj.get("info") or {})
    return nodes, ports, links


_LEFT = ("_FL", "_L", "_LEFT", "_1")
_RIGHT = ("_FR", "_R", "_RIGHT", "_2")


def _channel(port_props):
    """The audio channel of a port, from its properties or its name. MONO if it can't be told."""
    channel = port_props.get("audio.channel")
    if channel:
        return channel
    name = str(port_props.get("port.name", "")).upper()
    if name.endswith(_LEFT):
        return "FL"
    if name.endswith(_RIGHT):
        return "FR"
    return "MONO"


def _is_recorder(props):
    """Whether the node is an app stream that records audio."""
    media_class = str(props.get("media.class", ""))
    if media_class.startswith(("Stream/Input/Audio", "Stream/Duplex/Audio")):
        return True
    # JACK clients (e.g. via pipewire-jack) have no media.class but are still recorders.
    return not media_class and props.get("client.api") == "jack"


def _node_ids(nodes, name):
    """The IDs of all nodes with this name."""
    return {nid for nid, n in nodes.items() if _props(n).get("node.name") == name}


def _recorders(objects, source_name, exclude_prefix=""):
    """The app ports currently recording from the source, e.g. Discord listening to a microphone.
    Monitor streams like level meters are left out.

    Args:
        objects: The graph from dump().
        source_name: The node name of the source.
        exclude_prefix: Leave out recorders whose node name starts with this, e.g. our own.

    Returns:
        The port IDs with the node's properties and the port's channel.
    """
    nodes, ports, links = index(objects)
    sources = _node_ids(nodes, source_name)
    found = {}
    if not sources:
        return found
    for link in links:
        if _int(link.get("output-node-id")) not in sources:
            continue
        node = nodes.get(_int(link.get("input-node-id")))
        if node is None:
            continue
        p = _props(node)
        if not _is_recorder(p):
            continue
        if exclude_prefix and str(p.get("node.name", "")).startswith(exclude_prefix):
            continue
        if _truthy(p.get("stream.monitor")):
            continue
        port_id = _int(link.get("input-port-id"))
        port = ports.get(port_id)
        if port is not None:
            found[port_id] = (p, _channel(_props(port)))
    return found


def recorder_ports(objects, source_name, exclude_prefix=""):
    """The ports recording from the source, as (port ID, channel), see _recorders()."""
    return sorted((pid, channel) for pid, (_p, channel) in _recorders(objects, source_name, exclude_prefix).items())


def recorder_apps(objects, source_name, exclude_prefix=""):
    """The names of the apps recording from the source, see _recorders()."""
    names = {
        p.get("application.name") or p.get("node.description") or p.get("node.name") or "?"
        for p, _channel in _recorders(objects, source_name, exclude_prefix).values()
    }
    return sorted(names, key=str.lower)


def output_ports(objects, node_name):
    """The output ports of the node, as (port ID, channel). Monitor ports are left out."""
    nodes, ports, _links = index(objects)
    ids = _node_ids(nodes, node_name)
    result = []
    for port_id, port in ports.items():
        p = _props(port)
        if (port.get("info") or {}).get("direction") != "output":
            continue
        if _int(p.get("node.id")) not in ids or _truthy(p.get("port.monitor")):
            continue
        result.append((port_id, p.get("audio.channel") or ""))
    return sorted(result)


# Same channel to same channel; mono inputs get every channel, unknown layouts are spread round-robin.
def plan_links(out_ports, in_ports):
    if not out_ports:
        return []
    by_channel = {channel: pid for pid, channel in out_ports}
    pairs = []
    for i, (in_id, channel) in enumerate(in_ports):
        if channel in by_channel:
            pairs.append((by_channel[channel], in_id))
        elif channel in ("MONO", ""):
            pairs.extend((pid, in_id) for pid, _ch in out_ports)
        else:
            pairs.append((out_ports[i % len(out_ports)][0], in_id))
    return pairs


def wait_for_output_ports(node_name, timeout=3.0, cancelled=lambda: False):
    """Waits until the node has output ports, e.g. right after a playback started.
    Returns them, or an empty list after the timeout or when cancelled.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not cancelled():
        ports = output_ports(dump(), node_name)
        if ports:
            return ports
        time.sleep(0.05)
    return []


def link(out_id, in_id):
    """Links two ports with pw-link. Errors are ignored, e.g. if the link already exists."""
    try:
        subprocess.run(["pw-link", str(out_id), str(in_id)], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
