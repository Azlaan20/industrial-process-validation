# Running it

## Local, Windows or Linux

You need Python 3.11 to 3.14 and [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/Azlaan20/industrial-process-validation
cd industrial-process-validation
uv sync --no-default-groups
uv run --no-default-groups procval serve
```

The command prints two addresses. The first one is view only. The second one contains the tokens for the operator and for the simulation. Open it, then press **Power on** and **Start**.

| Option | Default | Meaning |
|---|---|---|
| `--port` | 8080 | HMI |
| `--modbus-port` | 15020 | Modbus TCP |
| `--host` | 127.0.0.1 | loopback addresses only |

## Container

```
docker compose up --build --detach
docker compose logs hmi
```

The log shows the address with the tokens. The container is built and operated in CI on every change. It was not tried on a Windows computer.

## Online replay

[azlaan20.github.io/industrial-process-validation](https://azlaan20.github.io/industrial-process-validation/) shows recorded runs. It is static, so nothing can be controlled there.

## Reading the registers with your own client

With the server running, any Modbus TCP client on the same computer can read `127.0.0.1:15020`: unit 1 or 2, function 4. The map is in [REFERENCE.md](REFERENCE.md#modbus-registers).

## Troubleshooting

| Problem | Cause and solution |
|---|---|
| `port 15020 is in use` | another copy is running. Stop it or use `--modbus-port` |
| "View only" on the screen | the address without tokens was opened |
| Start is refused | the state must be READY. In FAULT: acknowledge, reset, wait 5 s, start |
| Reset does not clear the alarm | its condition is still there, or it was not acknowledged |
| "No connection to the local server" | the server was stopped. The values on the screen are old |
| The process time falls behind at 10× | the computer is busy. The simulation continues from there and skips nothing |
| Paths too long on Windows | clone into a short folder, or `git config core.longpaths true` |

## Not for production

There is no redundancy, no user management, no encrypted transport and no real-time operating system. The software must not control real equipment.
