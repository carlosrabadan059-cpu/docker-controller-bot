#!/usr/bin/env python3
"""
Container clean-up through the whole real path, against a real Docker daemon,
without risk to anything the script did not create.

    python3 docs/swarm-beta1/isolated_prune_check.py

Path exercised, unmodified: the /prune confirmation button, the dispatcher
(`button_controller`, with its admin check), `cb_prune`, `DockerManager.
prune_containers`, `_prune_standalone_containers` and the real
`remove_container` calls.

Safety, in layers:
  1. Every resource is named `dcbprune-<run id>-...` and labelled
     `dcbprune=<run id>`. Only those are ever removed by the script's cleanup.
  2. The client the bot uses is wrapped in a guard: `containers()` only shows
     containers carrying this run's label, and `remove_container` refuses any
     ID that is not one of the containers this script created. A foreign
     stopped container therefore can neither be listed nor removed, even if
     the bot's selection were wrong.
  3. Swarm tasks are simulated with the labels Docker puts on them
     (`com.docker.swarm.task.*`) on ordinary containers, so no Swarm is needed
     and nothing is initialised. A real Swarm was already validated in phase 3.
  4. Telegram is stubbed; the token is synthetic.

What the guard cannot prove: that the unguarded bot would leave a foreign
container alone beyond what its own filters do. For that, run the daemon
isolated (docker:dind) — see docs/swarm-beta1/DEPLOYMENT.md.

Needs a daemon on the default socket and the image alpine:3.25.0 (already
used by the project's own real-Docker tests). Exit code 0 only if every
assertion held.
"""
import os
import re
import sys
import uuid
from unittest.mock import MagicMock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "tests"))
import harness

core, store, _root = harness.load_bot(real_docker=True)
import callbacks  # noqa: E402  (registered by load_bot)
import docker  # noqa: E402

RUN = uuid.uuid4().hex[:8]
LABEL = {"dcbprune": RUN}
IMAGE = "alpine:3.25.0"
real = docker.from_env()
created = {}  # name -> id


def make(name, labels=None, command=None, volume=None, stay_up=False):
	kw = dict(name=f"dcbprune-{RUN}-{name}", labels={**LABEL, **(labels or {})}, detach=True)
	if volume:
		kw["volumes"] = {volume: {"bind": "/data", "mode": "rw"}}
	c = real.containers.create(IMAGE, command or ["true"], **kw)
	c.start()
	if not stay_up:
		c.wait()
	created[name] = c.id
	return c


class Guard:
	"""The only API the bot gets: sees and removes this run's containers alone."""

	def __init__(self, api):
		self._api = api
		self.removed = []

	def __getattr__(self, name):
		return getattr(self._api, name)

	def containers(self, *args, **kwargs):
		return [c for c in self._api.containers(*args, **kwargs) if (c.get("Labels") or {}).get("dcbprune") == RUN]

	def remove_container(self, container, *args, **kwargs):
		assert container in created.values(), f"GUARD: refused to remove {container}, not created by this run"
		self.removed.append(container)
		return self._api.remove_container(container, *args, **kwargs)


class GuardedClient:
	def __init__(self):
		self.api = Guard(real.api)
		self.containers = real.containers
		self.volumes = real.volumes
		self.images = real.images


def exists(name):
	try:
		real.containers.get(created[name])
		return True
	except docker.errors.NotFound:
		return False


failures = []


def check(condition, text):
	print(("PASS " if condition else "FAIL ") + text)
	if not condition:
		failures.append(text)


try:
	real.images.get(IMAGE)
except docker.errors.ImageNotFound:
	sys.exit(f"{IMAGE} is not present locally; pull it first.")

vol = real.volumes.create(name=f"dcbprune-{RUN}-vol", labels=LABEL)
try:
	make("stopped-plain", volume=vol.name)
	make("stopped-with-volume", volume=vol.name)
	make("running", command=["sleep", "600"], stay_up=True)
	make("swarm-task-exited", labels={"com.docker.swarm.task.id": "t", "com.docker.swarm.service.id": "s"})
	make("swarm-task-partial", labels={"com.docker.swarm.task": ""})
	# A stopped container of someone else, as the guard's target: unlabelled by this run.
	foreign = real.containers.create(IMAGE, ["true"], name=f"dcbprune-{RUN}-foreign", labels={"dcbprune-foreign": RUN})
	foreign.start(); foreign.wait()

	host_id = core.host_registry.local_host_id()
	guarded = GuardedClient()
	# The bot reaches the daemon through the registry; hand it the guarded client for this host.
	core.host_registry.slow_client = lambda _host: guarded
	owner = core.manager(host_id)
	owner.client = guarded

	sent, documents = [], []
	core.send_message = lambda **kw: (sent.append(kw), MagicMock(message_id=len(sent)))[1]
	core.send_document = lambda **kw: documents.append(kw)
	core.delete_message = lambda *a, **k: None

	def press(data):
		call = MagicMock()
		call.data, call.id = data, f"q{len(sent)}"
		call.from_user.id = int(str(core.TELEGRAM_ADMIN).split(",")[0])
		call.message.id, call.message.chat.id, call.message.chat.type = 2, call.from_user.id, "private"
		core.button_controller(call)

	# 1. The confirmation step
	press(f"prune|confirmPruneContainers|{host_id}")
	buttons = [b.callback_data for row in sent[-1]["reply_markup"].keyboard for b in row]
	check(f"prune|pruneContainers|{host_id}" in buttons, f"confirmation offers the prune button: {buttons}")
	check(not any(not exists(n) for n in created), "nothing removed by asking for confirmation")

	# 2. The confirmed prune, through the dispatcher and the callback
	sent.clear()
	press(f"prune|pruneContainers|{host_id}")
	check(not exists("stopped-plain") and not exists("stopped-with-volume"), "stopped ordinary containers removed")
	check(exists("running"), "running container kept")
	check(exists("swarm-task-exited"), "exited Swarm task kept (full markers)")
	check(exists("swarm-task-partial"), "exited Swarm task kept (single, empty marker)")
	check(real.containers.get(foreign.id) is not None, "foreign stopped container untouched")
	check(sorted(guarded.api.removed) == sorted([created["stopped-plain"], created["stopped-with-volume"]]),
		  "exactly the two expected IDs were removed, no force")
	try:
		real.volumes.get(vol.name); kept = True
	except docker.errors.NotFound:
		kept = False
	check(kept, "named volume used by the removed containers kept")
	check(len(documents) == 1, "details document sent once")
	caption = re.sub(r"<[^>]+>", "", str(documents[0].get("caption")))
	skipped = core.get_text("prune_swarm_tasks_skipped", 2)
	check(skipped in caption, f"report says 2 Swarm tasks were skipped: {caption[:200]!r}")

	# 3. Second run: nothing left to remove
	sent.clear(), documents.clear()
	press(f"prune|pruneContainers|{host_id}")
	check(guarded.api.removed.__len__() == 2 and documents == [], "second prune removes nothing and sends no file")
finally:
	# Only what this run created: by ID and by label, never by name pattern alone.
	for c in real.containers.list(all=True, filters={"label": f"dcbprune={RUN}"}):
		c.remove(force=True)
	for c in real.containers.list(all=True, filters={"label": f"dcbprune-foreign={RUN}"}):
		c.remove(force=True)
	try:
		real.volumes.get(f"dcbprune-{RUN}-vol").remove(force=True)
	except docker.errors.NotFound:
		pass

print(f"\n{len(failures)} failure(s)" if failures else "\nALL CHECKS PASSED")
sys.exit(1 if failures else 0)
