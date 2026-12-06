"""JSON persistence and extensible single-user demo account repository."""
from pathlib import Path
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import uuid
import threading
import time
from copy import deepcopy


def read_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def write_json(path, value):
    """Atomic replacement: a failed write cannot leave half a JSON document."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class BackgroundJSONWriter:
    """Coalesce pending snapshots; never perform remote writes on the UI thread."""
    def __init__(self, path):
        self.path = Path(path)
        self._condition = threading.Condition()
        self._pending = None
        self._running = False
        self._error = None
        self._highest_revision = -1

    def submit(self, snapshot):
        with self._condition:
            revision = snapshot.get("write_revision", 0)
            if revision < self._highest_revision:
                return
            self._highest_revision = revision
            self._pending = deepcopy(snapshot)
            self._error = None
            self._start_locked()

    def _start_locked(self):
        if not self._running and self._pending is not None:
            self._running = True
            threading.Thread(target=self._work, daemon=True, name="gba-drive-sync").start()

    def _work(self):
        while True:
            with self._condition:
                snapshot, self._pending = self._pending, None
                if snapshot is None:
                    self._running = False
                    self._condition.notify_all()
                    return
            try:
                write_json(self.path, snapshot)
            except Exception as exc:
                with self._condition:
                    # Keep the latest snapshot available for retry; never overwrite it with an older one.
                    if self._pending is None:
                        self._pending = snapshot
                    self._error = type(exc).__name__
                    self._running = False
                    self._condition.notify_all()
                    return

    def status(self):
        with self._condition:
            return "error" if self._error else "pending" if self._running or self._pending else "synced"

    def retry(self):
        with self._condition:
            self._error = None
            self._start_locked()

    def flush(self, timeout=15):
        """Explicit test/shutdown helper; ordinary UI actions never call this."""
        deadline = time.monotonic() + timeout
        with self._condition:
            while self._running and not self._error:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(remaining)
            return self._pending is None and not self._error


# A page reload can briefly leave two Streamlit sessions alive. Share a single ordered
# writer per path so an old in-flight write cannot overwrite a newer synced snapshot.
_WRITERS = {}
_WRITERS_LOCK = threading.Lock()


def background_writer(path):
    key = str(Path(path).resolve())
    with _WRITERS_LOCK:
        if key not in _WRITERS:
            _WRITERS[key] = BackgroundJSONWriter(path)
        return _WRITERS[key]


def new_profile(user_id, username, credential=None):
    return {"id": user_id, "username": username, "credential": credential,
            "learning": {"today": None, "tomorrow": None, "history": [],
                         "mode": None, "active_id": None}}


class UserStore:
    """Backend account methods; the UI deliberately starts as the static demo user."""
    def __init__(self, data_dir, max_users=1, async_persistence=False, cache_dir=None):
        self.path = Path(data_dir) / "users.json"
        self.max_users = max_users
        self.writer = None
        self.shadow_path = None
        empty = {"schema_version": 1, "users": {}, "write_revision": 0}
        # Read the durable store once, not on each answer or module selection.
        self._data = read_json(self.path, empty)
        if async_persistence:
            local_dir = Path(cache_dir or os.getenv("GBA_LOCAL_CACHE_DIR",
                                                   Path(tempfile.gettempdir()) / "gba_cache"))
            cache_id = hashlib.sha256(str(self.path.resolve()).encode()).hexdigest()[:24]
            self.shadow_path = local_dir / f"users-{cache_id}.json"
            shadow = read_json(self.shadow_path, None)
            self.writer = background_writer(self.path)
            # Recover a locally saved snapshot left unsynced by a previous server restart.
            if shadow and shadow.get("write_revision", 0) > self._data.get("write_revision", 0):
                self._data = shadow
                self.writer.submit(shadow)

    def _read(self):
        return self._data

    def get(self, user_id):
        return deepcopy(self._read()["users"].get(user_id))

    def save(self, profile):
        data = deepcopy(self._data)
        if profile["id"] not in data["users"] and len(data["users"]) >= self.max_users:
            raise ValueError("Demo user limit reached")
        data["users"][profile["id"]] = deepcopy(profile)
        data["write_revision"] = data.get("write_revision", 0) + 1
        if self.writer:
            # An atomic local journal is fast and survives same-runtime server restarts;
            # the single background writer mirrors the newest complete snapshot to Drive.
            write_json(self.shadow_path, data)
            self._data = data
            self.writer.submit(data)
        else:
            write_json(self.path, data)
            self._data = data

    def sync_status(self):
        return self.writer.status() if self.writer else "synced"

    def retry_sync(self):
        if self.writer:
            self.writer.retry()

    def flush(self, timeout=15):
        return self.writer.flush(timeout) if self.writer else True

    def ensure_demo(self):
        profile = self.get("demo")
        if profile is None:
            profile = new_profile("demo", "Demo Learner")
            self.save(profile)
        return profile

    @staticmethod
    def _digest(password, salt):
        return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()

    def register(self, username, password):
        """Future login UI can call this method. For the demo max_users defaults to 1."""
        username = username.strip()
        if not username or len(username) > 80 or len(password) < 8:
            raise ValueError("Username required; password must have at least 8 characters")
        if any(u["username"].casefold() == username.casefold() for u in self._read()["users"].values()):
            raise ValueError("Username already exists")
        salt = secrets.token_hex(16)
        profile = new_profile(uuid.uuid4().hex, username,
                              {"salt": salt, "digest": self._digest(password, salt)})
        self.save(profile)
        return profile["id"]

    def login(self, username, password):
        """Validate an enrolled account; credentialless static demo is not a login bypass."""
        for profile in self._read()["users"].values():
            credential = profile.get("credential")
            if profile["username"].casefold() == username.strip().casefold() and credential:
                actual = self._digest(password, credential["salt"])
                if hmac.compare_digest(actual, credential["digest"]):
                    return profile["id"]
        return None
