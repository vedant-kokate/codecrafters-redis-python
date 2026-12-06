"""RESP encoding helpers and framing of pipelined commands."""

def bulk(s):
    return f"${len(s)}\r\n{s}\r\n".encode()


def array(n):
    return f"*{n}\r\n".encode()


def integer(n):
    return f":{n}\r\n".encode()


def split_commands(data):
    commands = []
    pos = 0
    while pos < len(data):
        start = data.find(b"*", pos)

        if start == -1:
            break

        line_end = data.find(b"\r\n", start)
        if line_end == -1:
            break

        count = int(data[start + 1:line_end])
        command_pos = line_end + 2

        for _ in range(count):
            if command_pos >= len(data) or data[command_pos:command_pos + 1] != b"$":
                break

            length_end = data.find(b"\r\n", command_pos)
            if length_end == -1:
                break

            length = int(data[command_pos + 1:length_end])
            command_pos = length_end + 2 + length + 2

        else:
            commands.append(data[start:command_pos])
            pos = command_pos
            continue

        break

    return commands
