"""Users, passwords and per-connection authentication."""

import hashlib

from app.resp import array, bulk
from app.state import connection_auth, users

def handle_acl(parts):
    subcommand = parts[4].upper()
    if subcommand == "WHOAMI":
        return bulk("default")
    elif subcommand == "GETUSER":
        user_name = parts[6]
        user_data = users.get(user_name)
        print(f"User: {user_data}")
        response = array(4) +bulk("flags")
        if "nopass" in user_data["flags"]:
            response += array(1)+ bulk("nopass")
        else:
            response += array(0)
        response += bulk("passwords")
        if user_data["passwords"]:
            response += array(1) + bulk(user_data["passwords"])
        else:
            response += array(0)
        return  response
    elif subcommand == "SETUSER":
        user_name = parts[6]
        user_data = users.get(user_name)

        passwords = parts[8][1:]  # remove the >
        passwords_hash = hashlib.sha256(passwords.encode()).hexdigest()
        user_data["passwords"] = passwords_hash
        user_data["flags"].discard("nopass")
        print(f"Updated user: {user_data}")
        return b"+OK\r\n"
    else:
        return b"-ERR unknown ACL subcommand\r\n"


def handle_auth(conn, parts):
    username, password = parts[4], parts[6]
    user_password = users[username]["passwords"]
    password_hash = hashlib.sha256(password.encode()).hexdigest()
    if password_hash == user_password:
        connection_auth[conn] = True
        return b"+OK\r\n"

    return b"-WRONGPASS invalid username-password pair\r\n"


def pre_auth(conn, parts):
    user_name = "default"
    user_data = users[user_name]
    if "nopass" not in user_data["flags"] and not connection_auth.get(conn, True):
        return False
    return True


def startup_auth(conn):
    user_name = "default"
    user_data = users[user_name]
    if "nopass" not in user_data["flags"]:
        connection_auth[conn] = False
