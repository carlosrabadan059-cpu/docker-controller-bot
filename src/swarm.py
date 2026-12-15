"""Read-only inventory and task classification for the Telegram listing."""

from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, Future, wait
from dataclasses import dataclass, field
from datetime import datetime
import re
import threading
import time

from docker.errors import InvalidVersion

from container_listing import swarm_task_identity

# Keep one request per host in flight and give each host its own worker, so
# stalled daemons cannot use up the workers available to healthy peers.
_requests = {}
_requests_lock = threading.Lock()
_container_id_pattern = re.compile(r"[0-9a-f]{64}")
_terminal = {"complete", "shutdown", "failed", "rejected", "orphaned"}
_failures = {"failed", "rejected", "orphaned"}
_pending = {"new", "pending", "assigned", "accepted", "ready", "preparing", "starting"}
_retired = {"shutdown", "remove"}
_known_states = _terminal | _pending | {"running", "remove"}


@dataclass(frozen=True)
class Service:
	service_id: str
	name: str
	short_name: str
	group: str
	running: int
	desired: int | None
	state: str


@dataclass
class Inventory:
	clusters: dict = field(default_factory=dict)
	folded: dict = field(default_factory=dict)
	partial: set = field(default_factory=set)


def _mapping(value):
	return value if isinstance(value, dict) else {}


def _id(value):
	return value if isinstance(value, str) else ""


def _count(value):
	return value if type(value) is int and value >= 0 else None


def _timestamp(value):
	try:
		stamp = datetime.fromisoformat(value)
		return stamp if stamp.tzinfo is not None else None
	except (TypeError, ValueError):
		return None


def _request(host_id, working_client, read, args, discovery=None):
	with _requests_lock:
		previous = _requests.get(host_id)
		if previous:
			owner, operation, future, node = previous
			if owner is not working_client:
				return None
			if read is operation:
				return future
			# Discovery for a manager is available while its snapshot is in flight.
			return node if read is _node_info else None

		future = Future()
		_requests[host_id] = (working_client, read, future, discovery)

		def run():
			result = None
			try:
				result = read(*args)
			except Exception:
				# An unreachable daemon leaves the local inventory usable.
				pass
			finally:
				finished = time.monotonic()
				with _requests_lock:
					_requests.pop(host_id)
				future.set_result((finished, result))

		try:
			threading.Thread(target=run, daemon=True, name="swarm-list").start()
		except RuntimeError:
			_requests.pop(host_id)
			return None
		return future


def _result(future, deadline):
	finished, value = future.result()
	return value if finished <= deadline else None


def _read_nodes(hosts, client_for_host, deadline):
	futures = {}
	for host_id, (working_client, _) in hosts.items():
		if time.monotonic() >= deadline:
			break
		if working_client is not None:
			args = (host_id, working_client, client_for_host, deadline)
			future = _request(host_id, working_client, _node_info, args)
			if future is not None:
				futures[host_id] = future
	done, _ = wait(futures.values(), timeout=max(0, deadline - time.monotonic()))
	return {host_id: (future, result) for host_id, future in futures.items()
			if future in done and (result := _result(future, deadline)) is not None}


def _node_info(host_id, working_client, client_for_host, deadline):
	if time.monotonic() >= deadline:
		return None
	client = client_for_host(host_id, working_client) if client_for_host else working_client
	if client is not None and time.monotonic() < deadline:
		return _mapping(_mapping(client.info()).get("Swarm")), client


def _valid_rows(rows, *keys):
	if not isinstance(rows, list) or not all(
			isinstance(row, dict) and all(_id(row.get(key)) for key in keys) for row in rows):
		return False
	return len({row["ID"] for row in rows}) == len(rows)


def _read_cluster(client, deadline):
	if time.monotonic() >= deadline:
		return None
	try:
		services = client.api.services(status=True)
	except InvalidVersion:
		if time.monotonic() >= deadline:
			return None
		services = client.api.services()
	if time.monotonic() < deadline and _valid_rows(services, "ID"):
		tasks = client.api.tasks()
		if _valid_rows(tasks, "ID", "ServiceID"):
			return services, tasks


def _read_clusters(managers, deadline):
	remaining = deadline - time.monotonic()
	if remaining <= 0 or not managers:
		return {}
	pending = {}
	snapshots = {}

	def submit(cluster, candidates):
		for host_id, client, working_client, discovery in candidates:
			if time.monotonic() >= deadline:
				break
			future = _request(host_id, working_client, _read_cluster, (client, deadline), discovery)
			if future is not None:
				pending[future] = cluster

	def collect(done):
		for future in done:
			key = pending.pop(future)
			snapshot = _result(future, deadline)
			if snapshot is not None:
				snapshots.setdefault(key, snapshot)

	# Normally only one manager per cluster is queried. Start backups before
	# a stalled primary can consume the whole shared budget.
	for key, candidates in managers.items():
		submit(key, candidates[:1])
	backup_at = deadline - remaining * 2 / 3
	done, _ = wait(pending, timeout=max(0, backup_at - time.monotonic()))
	collect(done)
	for key, candidates in managers.items():
		if key not in snapshots:
			submit(key, candidates[1:])
	while pending and len(snapshots) < len(managers):
		done, _ = wait(pending, timeout=max(0, deadline - time.monotonic()), return_when=FIRST_COMPLETED)
		if not done:
			break
		collect(done)
	return snapshots


def _slot(task, mode):
	if mode == "Replicated":
		slot = _count(task.get("Slot"))
		return slot if slot else None
	if mode == "Global":
		return _id(task.get("NodeID")) or None
	return None


def _state(task):
	return _id(_mapping(task.get("Status")).get("State"))


def _container_id(task):
	status = _mapping(task.get("Status"))
	return _id(_mapping(status.get("ContainerStatus")).get("ContainerID"))


def _local_health(container):
	state = _mapping(container.attrs.get("State"))
	if (container.status != "running" or state.get("Running") is False or state.get("Error")
			or any(state.get(flag) is True for flag in ("Dead", "Paused", "Restarting"))):
		return "unavailable"
	return _id(_mapping(state.get("Health")).get("Status"))


def _service_view(service, tasks, local, conflicts):
	spec = _mapping(service.get("Spec"))
	labels = _mapping(spec.get("Labels"))
	name = _id(spec.get("Name")) or service["ID"]
	stack = _id(labels.get("com.docker.stack.namespace"))
	group = stack or _id(labels.get("com.docker.compose.project"))
	short_name = (name.removeprefix(f"{stack}_") or name) if stack else name
	mode_info = _mapping(spec.get("Mode"))
	mode = next(iter(mode_info), "") if len(mode_info) == 1 else ""
	job = mode in {"ReplicatedJob", "GlobalJob"}
	service_status = _mapping(service.get("ServiceStatus"))
	desired = _count(service_status.get("DesiredTasks"))
	if mode == "Replicated":
		desired = _count(_mapping(mode_info[mode]).get("Replicas"))
	iteration = _count(_mapping(_mapping(service.get("JobStatus")).get("JobIteration")).get("Index"))
	if job and iteration is not None:
		tasks = [task for task in tasks if _mapping(task.get("JobIteration")).get("Index") == iteration]
	update = _id(_mapping(service.get("UpdateStatus")).get("State"))

	# Match replica identity independently of generation. Use CreatedAt to
	# establish a successor because task order and Status.Timestamp can change.
	slots = {task["ID"]: _slot(task, mode) for task in tasks}
	active = [task for task in tasks if _state(task) == "running"]
	running = len(active)
	target = "complete" if job else "running"
	current = [task for task in tasks if task.get("DesiredState") == target]
	running_current = {task["ID"] for task in current if _state(task) == "running"}
	verified = set()
	folded = set()
	replacements = {}
	health = set()
	for task in active:
		task_id = task["ID"]
		if task_id not in running_current:
			continue
		slot = slots[task_id]
		stamp = _timestamp(task.get("CreatedAt"))
		status = _mapping(task.get("Status"))
		observed = {_local_health(container) for _, container in local.get(task_id, ())}
		health.update(observed)
		if (task_id in conflicts or not _id(task.get("NodeID")) or not _container_id_pattern.fullmatch(_container_id(task))
				or stamp is None or status.get("Err") or (slot is None and not job)):
			continue
		verified.add(task_id)
		if slot is not None and observed <= {"", "healthy"}:
			folded.add(task_id)
			if slot not in replacements or stamp > replacements[slot]:
				replacements[slot] = stamp

	has_failure = False
	ready = len({slots[task_id] or task_id for task_id in running_current})
	for task in tasks:
		task_id = task["ID"]
		slot = slots[task_id]
		state = _state(task)
		retired = _id(task.get("DesiredState")) in _retired
		historical = False
		if retired and state in _terminal and slot in replacements:
			stamp = _timestamp(task.get("CreatedAt"))
			historical = stamp is not None and replacements[slot] > stamp
		if historical:
			folded.add(task_id)

		failed = state in _failures or bool(_mapping(task.get("Status")).get("Err"))
		if failed and not historical:
			has_failure = True

	unknown_task = any(_state(task) not in _known_states or _id(task.get("DesiredState")) not in _known_states
					   for task in tasks)
	if verified != running_current or (not job and mode not in {"Replicated", "Global"}):
		unknown_task = True
	starting = any(_state(task) in _pending for task in current)
	updating = update in {"updating", "rollback_started"}
	completed = _count(service_status.get("CompletedTasks")) or 0
	total = _count(_mapping(mode_info.get("ReplicatedJob")).get("TotalCompletions"))
	job_finished = job and iteration is not None and completed > 0 and (
		(total is not None and completed >= total) if mode == "ReplicatedJob" else desired == 0)
	if update in {"paused", "rollback_paused"} or "unhealthy" in health:
		state = "error"
	elif mode == "Replicated" and desired == 0 and not running and not unknown_task:
		state = "stopped"
	elif job_finished:
		state = "completed"
	elif has_failure or (desired is not None and desired > 0 and not ready and not job
						 and not (unknown_task or starting or updating)):
		state = "error"
	elif updating:
		state = "updating"
	elif desired is None or unknown_task or (job and iteration is None):
		state = "unknown"
	elif ready != desired or health - {"", "healthy"} or desired == 0:
		state = "degraded"
	else:
		state = "healthy"

	return Service(service["ID"], name, short_name, group, running, desired, state), folded


def _project_cluster(snapshot, hosts, nodes, cluster_id, node_clusters, view, complete_hosts):
	services, tasks = snapshot
	tasks_by_service = defaultdict(list)
	tasks_by_id = {}
	tasks_by_container = defaultdict(set)
	for task in tasks:
		tasks_by_service[task["ServiceID"]].append(task)
		tasks_by_id[task["ID"]] = task
		if _container_id_pattern.fullmatch(_container_id(task)):
			tasks_by_container[_container_id(task)].add(task["ID"])

	local = defaultdict(list)
	conflicts = set()
	for host_id, (_, containers) in hosts.items():
		node = nodes.get(host_id) or {}
		node_id = _id(node.get("NodeID"))
		known_cluster = _id(_mapping(node.get("Cluster")).get("ID"))
		possible_clusters = {known_cluster} if known_cluster else node_clusters.get(node_id, set())
		if cluster_id not in possible_clusters:
			continue
		if host_id in complete_hosts and len(possible_clusters) == 1 and node_id:
			present = {container.id for container in containers}
			for task in tasks:
				if task.get("NodeID") == node_id and _state(task) == "running" and _container_id(task) not in present:
					conflicts.add(task["ID"])
		for container in containers:
			service_id, task_id = swarm_task_identity(container)
			related = tasks_by_container.get(container.id, set())
			if task_id in tasks_by_id:
				related = related | {task_id}
			for candidate_id in related:
				task = tasks_by_id[candidate_id]
				label_node = _mapping(container.labels).get("com.docker.swarm.node.id", node_id)
				if (len(possible_clusters) == 1 and candidate_id == task_id and task["ServiceID"] == service_id
						and node_id and task.get("NodeID") == label_node == node_id
						and _container_id_pattern.fullmatch(_container_id(task)) and _container_id(task) == container.id):
					local[task_id].append((host_id, container))
				else:
					conflicts.add(candidate_id)

	rows = []
	for service in services:
		row, folded = _service_view(service, tasks_by_service[service["ID"]], local, conflicts)
		rows.append(row)
		for task_id in (folded & local.keys()) - conflicts:
			task_running = _state(tasks_by_id[task_id]) == "running"
			for host_id, container in local[task_id]:
				if ((task_running and container.status == "running")
						or (not task_running and container.status in {"exited", "dead"})):
					view.folded.setdefault(host_id, set()).add(container.id)
	view.clusters[cluster_id] = rows
	return {host_id for matches in local.values() for host_id, _ in matches}


def inventory(hosts, timeout=5, client_for_host=None, complete_hosts=()):
	"""Build a view, checking absence only on explicitly complete node inventories."""
	started = time.monotonic()
	deadline = started + timeout
	discoveries = _read_nodes(hosts, client_for_host, started + timeout / 3)
	nodes = {}
	managers = defaultdict(list)
	for host_id, (discovery, (node, client)) in discoveries.items():
		nodes[host_id] = node
		if node and node.get("LocalNodeState") == "active" and node.get("ControlAvailable") is True:
			cluster_id = _id(_mapping(node.get("Cluster")).get("ID"))
			if cluster_id:
				managers[cluster_id].append((host_id, client, hosts[host_id][0], discovery))
	snapshots = _read_clusters(managers, deadline)
	node_clusters = defaultdict(set)
	for cluster_id, (_, tasks) in snapshots.items():
		for task in tasks:
			if node_id := _id(task.get("NodeID")):
				node_clusters[node_id].add(cluster_id)
	view = Inventory()
	associated = set()
	for cluster_id, snapshot in snapshots.items():
		associated.update(_project_cluster(snapshot, hosts, nodes, cluster_id, node_clusters, view, complete_hosts))

	for host_id, (_, containers) in hosts.items():
		node = nodes.get(host_id) or {}
		cluster_id = _id(_mapping(node.get("Cluster")).get("ID"))
		swarm_seen = node.get("LocalNodeState") == "active" or any(
			any(swarm_task_identity(container)) for container in containers)
		if swarm_seen and cluster_id not in view.clusters and host_id not in associated:
			view.partial.add(host_id)
	return view
