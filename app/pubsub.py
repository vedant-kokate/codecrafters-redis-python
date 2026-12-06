"""SUBSCRIBE, UNSUBSCRIBE and PUBLISH."""

from app.resp import array, bulk, integer
from app.state import client_subscriptions, subscriptions, subscriptions_lock

def handle_subscribe(conn, parts):
    channels = parts[4::2]

    with subscriptions_lock:
        subscribed = client_subscriptions.setdefault(conn, set())

        response = []
        for channel in channels:
            subscriptions.setdefault(channel, []).append(conn)
            subscribed.add(channel)

            response += [
                array(3),
                bulk("subscribe"),
                bulk(channel),
                integer(len(subscribed)),
            ]
    return b"".join(response)


def handle_publish(conn, parts):
    channel = parts[4]
    message = parts[6]
    for subscriber in subscriptions.get(channel, []):
        try:
            subscriber.sendall(array(3) + bulk("message") + bulk(channel) + bulk(message))
        except Exception as e:
            print(f"Error sending message to subscriber: {e}")

    return integer(len(subscriptions.get(channel, [])))


def handle_unsubscribe(conn, parts):
    channels = parts[4::2]
    with subscriptions_lock:
        subscribed = client_subscriptions.get(conn, set())
        for channel in channels:
            if channel in subscribed:
                subscribed.remove(channel)
                subscriptions[channel].remove(conn)
                if not subscriptions[channel]:
                    del subscriptions[channel]
    response = []
    for channel in channels:
        response.append(array(3))
        response.append(bulk("unsubscribe"))
        response.append(bulk(channel))
        response.append(integer(len(subscriptions.get(channel, []))))
    return b"".join(response)
