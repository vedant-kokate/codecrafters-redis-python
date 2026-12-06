"""Shared server state: the keyspace, users, replicas, subscriptions and their locks."""

import threading

global_store = {}


users = {
    "default": {
        "flags": {"on", "nopass"},
        "passwords": None,
    }
}


users_lock = threading.RLock()


connection_auth = {}


conditions = {}


conditions_lock = threading.Lock()


replica_acks = {}


replica_ack_cond = threading.Condition()


key_versions = {}


key_versions_lock = threading.Lock()


server = {
    "role": "master",
    "master_conn": None,
    "offset": 0,
}


subscriptions = {}


client_subscriptions = {}


subscriptions_lock = threading.Lock()


replicas_lock = threading.Lock()


replicas = []


def get_condition(key):
    with conditions_lock:
        if key not in conditions:
            conditions[key] = threading.Condition()
        return conditions[key]


def get_key_version(key):
    with key_versions_lock:
        return key_versions.get(key, 0)


def increment_key_version(key):
    with key_versions_lock:
        key_versions[key] = key_versions.get(key, 0) + 1
