# Reaching internal-only mode from another machine

pgmanager's `internal` mode publishes HAProxy only on `127.0.0.1:8081`. It is never bound to a LAN interface, so nothing on your local network can reach it. This guide explains how to reach it securely from another machine using Tailscale, and what Tailscale is.

## What is Tailscale?

Tailscale is a private VPN/mesh network for your own devices. You install it on each machine and sign in with the same account; the devices then form a private network called a **tailnet**. Each device gets a stable address (`100.x.y.z`) and a MagicDNS name (`server.your-tailnet.ts.net`). Only devices signed in to your tailnet can connect to each other. No ports are opened on your router or LAN.

## What is Tailscale Serve?

`tailscale serve` is a built-in Tailscale command that forwards a port on one device to other devices in your tailnet. For example:

```bash
tailscale serve --bg --tcp=8081 tcp://127.0.0.1:8081
```

This tells Tailscale: "accept connections from my tailnet on port 8081 and pass them to `127.0.0.1:8081` on this machine." It is **tailnet-only** — not public. (Tailscale Funnel is the public-internet variant; do not use it for this.)

The `--bg` flag makes the rule persistent: it keeps running after you log out, survives `tailscale down` / `tailscale up`, and comes back after a reboot. You run it once. Confirm with `tailscale serve status`.

## Steps

1. Install Tailscale on the server and sign in. Note its MagicDNS name with `tailscale status`.
2. Use internal-only mode in `.env`:

   ```env
   COMPOSE_PROFILES=internal
   ```

   Then restart:

   ```bash
   make up
   ```

3. On the server, forward the loopback port to your tailnet (one time):

   ```bash
   tailscale serve --bg --tcp=8081 tcp://127.0.0.1:8081
   ```

4. From another device in your tailnet, connect using the server's MagicDNS name (or `100.x.y.z`):

   - Panel: `https://<server>.<tailnet>.ts.net:8081`
   - PostgreSQL: `postgresql://USER:PASS@<server>.<tailnet>.ts.net:8081/DB?sslmode=require`

HAProxy still inspects the first bytes and routes browser traffic to the panel and PostgreSQL traffic to PgBouncer, so both work on the same port.

## Managing the rule

```bash
tailscale serve status              # shows the forwarder and "tailnet only"
tailscale serve --tcp=8081 off      # remove just this forwarder
tailscale serve reset               # remove all Serve rules
```

## Alternative: SSH tunnel

If you do not use Tailscale, forward the port over SSH instead:

```bash
ssh -L 8081:localhost:8081 user@server
```

Then connect to `localhost:8081` on the client machine.
