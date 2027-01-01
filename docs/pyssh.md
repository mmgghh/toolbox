# `pyssh` — SSH tunnels and transfers

Also available as `toolbox ssh`.

```
connect         Open a connection to a host, with any forwards you need
forward         Bring a remote service to a local port
reverse         Expose a local service on the remote server
tunnel          SOCKS5 proxy through one remote server
double-tunnel   SOCKS5 proxy to server 2, reached through server 1
exec            Run a command on one host, or on every host with a tag
clipboard       Relay clipboard text through a remote host
sync            Copy files or directories over SSH with rsync
hosts           List the hosts pyssh can reach, and manage their tags
secret          Passwords for hosts in your ~/.ssh/config
keygen          Generate an SSH key
copy-id         Install your public key on a host
check           Check that a host is reachable and authentication works
status          List sessions started by pyssh
stop            Stop a background session
```

These are thin wrappers around the system `ssh` and `rsync` binaries, not an
SSH implementation. Arguments are passed as argument lists, never through a
shell, so paths with spaces and quotes are safe.

---

## Server specs

```
user@host
user@host:port
user:password@host:port
```

Or use the name of a host in your `~/.ssh/config`:

```shell
pyssh tunnel -s mpars-bi -p 9998
pyssh sync -s ./site -d mpars-bi:/srv/site
```

A value containing `@` is parsed as a spec; anything else is handed to ssh as a
host name, so `~/.ssh/config` decides the hostname, user, port, identity file
and `ProxyJump`. pyssh does not parse your ssh config — it asks `ssh -G`.

Or keep it in a file and pass `--server-conf`; the first non-empty,
non-comment line is used:

```text
# ~/.config/pytoolbox/vps.conf
me:secret@vps.example.com:22
```

**Authentication.** Key authentication is the default path — pass
`-i/--identity` or rely on your agent and `~/.ssh/config`. When a spec
includes a password, `sshpass` is required; the password is written to an
owner-only (`0600`) file under `$XDG_RUNTIME_DIR/pytoolbox`, handed to
`sshpass -f`, and deleted as soon as the handshake completes. It never appears
in the process list.

## Secrets and tags

`~/.ssh/config` says how to reach a host. It cannot hold a password and has
no notion of grouping, so pyssh stores exactly those two things, keyed by ssh
config host name, in an owner-only `ssh.json` beside its other config.

```shell
pyssh secret set prod-web        # prompts, stores in the OS keyring
pyssh secret list
pyssh hosts tag add prod web1 web2
pyssh hosts --tag prod
```

| Tier | Where the password lives | When |
| --- | --- | --- |
| `none` | nowhere — key file, agent or PKCS#11 | the default, and always preferable |
| `keyring` | the OS keyring | whenever a backend works |
| `plaintext` | the 0600 `ssh.json` | only with `--insecure-plaintext` |

Install the keyring extra from the Toolbox checkout: `python -m pip install '.[secrets]'`.

**Termux.** There is no keyring backend on Termux — `keyring`'s Linux backend
is D-Bus SecretService, which Termux does not run, and `termux-keystore`
cannot store arbitrary data (it does `generate`, `sign`, `verify`, `list` and
`delete`, and nothing else). Use key authentication instead. Android's
hardware keystore can hold the key itself through
[tergent](https://github.com/aeolwyr/tergent), a PKCS#11 provider — set
`PKCS11Provider` in `~/.ssh/config` and pyssh picks it up like any other
setting.

## `tunnel`

Opens a SOCKS5 proxy through one server. Useful when your machine has
restricted internet access but can reach a server that does not.

```shell
pyssh tunnel -s me@vps.example.com -p 9998
pyssh tunnel -s me@vps.example.com -i ~/.ssh/id_ed25519 --background
pyssh tunnel --server-conf ~/.config/pytoolbox/vps.conf --reconnect --public
```

| Option | Meaning |
| --- | --- |
| `-p, --local-port` | Port the proxy listens on (default 9998) |
| `--public` | Bind `0.0.0.0` so other devices on the LAN can use it |
| `-i, --identity` | Private key file |
| `-o, --ssh-option` | Extra `ssh -o` option, repeatable |
| `-b, --background` | Return immediately, leaving the tunnel running |
| `--reconnect` | Re-test the proxy and rebuild it when it stops working |
| `--check-url` | URL used by `--reconnect` (default: a 204 endpoint) |

Then point clients at `socks5://localhost:9998`.

The command waits until the port is actually listening before reporting
success, so a failed login is reported instead of a silently dead tunnel. In
the foreground it stays up until Ctrl-C and cleans up its child processes on
exit.

`--reconnect` checks connectivity through the proxy every 15 seconds and
rebuilds the tunnel when the check fails. It needs the `socks` extra
(from the Toolbox checkout, `python -m pip install '.[socks]'`). To test whether a *specific* site is
reachable, point `--check-url` at it.

**Host keys.** When a password is used, `tunnel` refuses to connect to a host
that is not already in `~/.ssh/known_hosts`, and prints the command that fixes
it. Key authentication is unaffected.

## `double-tunnel`

For when your machine can reach server 1 but not server 2, and only server 2
has unrestricted access. Traffic flows you → server 1 → server 2 → internet.

```shell
pyssh double-tunnel \
  --server1 me@bridge.example.com:22 \
  --server2 me@target.example.com:22 \
  --lp1 9998 --lp2 9999
```

`--lp1` is the local port forwarded to server 2's SSH port; `--lp2` is where
the SOCKS proxy listens. It takes the same options as `tunnel`.

**Host keys.** When a password is used, both hops are checked against
`~/.ssh/known_hosts` before either connects, and the first hop stays strict
for its own connection. The second hop's ssh process dials the local loopback
bridge rather than server 2 directly, so it has no `known_hosts` entry of its
own to enforce; the pre-flight check against server 2's real key is what
guards it.

## `connect`, `forward` and `reverse`

`connect` is the general command; `forward` and `reverse` are presets over it.

```shell
pyssh connect prod                                   # interactive shell
pyssh connect prod -L 5432:db.internal:5432 -b       # background local forward
pyssh connect prod -R 8080:localhost:3000 -D 1080 -b # several at once
pyssh forward prod -L 6379:cache:6379
pyssh reverse prod -R 1080                           # SOCKS proxy for the server
```

**Backgrounding.** `-b` uses ssh's own `-f`, so the command returns only once
authentication has succeeded — and, for a `-R` forward, only once the server
has actually bound the port. A failure is reported instead of leaving a dead
tunnel behind. The session is usually tracked by a control socket, so `pyssh
stop` closes it cleanly with `ssh -O exit` rather than signalling a PID. There
is no control socket on Windows, or when the runtime path is too long for a
Unix socket; pyssh then warns that it cannot track the session, and `pyssh
status`/`pyssh stop` will not know about it even though it keeps running.

**`--public`** changes the *default* bind address pyssh fills in for `-L`/`-D`
forwards that do not name one, from `127.0.0.1` to `0.0.0.0`. It does not
override a bind address you do type: `-L 0.0.0.0:5432:db.internal:5432` binds
every interface with or without `--public`, and adding `--public` to
`-L 127.0.0.1:5432:db.internal:5432` still binds loopback only.

**`--public` on a reverse forward** asks the *server* to bind `0.0.0.0`, which
sshd refuses unless its `GatewayPorts` is `yes` or `clientspecified`. The
default is `no`, so pyssh warns rather than reporting a public listener that
is not reachable.

## `exec`

```shell
pyssh exec prod 'uptime'
pyssh exec prod --cd /srv/app --env CI=1 'git pull && make'
pyssh exec prod --sudo 'systemctl restart nginx'
pyssh exec --tag prod --parallel 8 'systemctl is-active nginx'
pyssh exec --tag prod 'uptime' --json
pyssh exec prod -- curl --verbose https://example.com
```

Arguments are joined with spaces and interpreted by the **remote** shell,
exactly as `ssh host cmd` does — quote anything with pipes, globs or
semicolons that the far side should expand.

**`exec` has no short options of its own**, unlike pyssh's other commands —
there is no `-P`, `-t`, `-i` or `-o`, only `--parallel`, `--tty`, `--identity`
and `--ssh-option`. This is deliberate: pyssh's own options are matched
anywhere on the line, including after NAME, and a remote command containing
`-o`, `-i`, `-t` or `-v` is common (`grep -o`, `sort -o`, `rm -i`, `tar -t`,
`curl -v`). With no short options to collide with, these now pass straight
through untouched, no `--` needed:

```shell
pyssh exec prod sort -o result.txt data.txt   # sends: sort -o result.txt data.txt
pyssh exec prod curl -v https://example.com   # sends: curl -v https://example.com
```

pyssh's own **long** options are still matched anywhere on the line, so `--`
remains the escape for a remote command that happens to use one of those
spellings itself — `--verbose` is the common case:

```shell
pyssh exec prod -- curl --verbose https://example.com   # sends: curl --verbose https://example.com
```

| Option | Meaning |
| --- | --- |
| `--tag TAG` | Run on every host carrying TAG instead of one NAME |
| `--parallel N` | Run on up to N hosts at once (default 1) |
| `--cd DIR` | Run the command in DIR |
| `--env NAME=VALUE` | Export a variable first. Repeatable |
| `--sudo` | Run as root with `sudo -n`; needs passwordless sudo there |
| `--tty` | Force a TTY, for interactive remote programs |
| `--identity` | Private key file |
| `--ssh-option` | Extra `ssh -o` option, repeatable |
| `--json` | One record per host: name, exit code, stdout, stderr |

**Output and exit codes.** One host's output passes straight through, so
`pyssh exec prod 'cat log' > log` works. A group's output is prefixed with the
host name and grouped per host. A single host propagates the remote command's
own exit code; a group exits non-zero if any host failed.

`--sudo` applies to the command as written, so on a pipeline it covers only the
first stage — wrap the whole thing in `sh -c '...'` if you need more. Group runs
add `BatchMode=yes` unless a stored password is in play, so a host that would
prompt fails instead of hanging.

**Host keys.** When a password is used, `exec` refuses to connect to a host
that is not already in `~/.ssh/known_hosts`, and prints the command that fixes
it — sending a password to an unverified host and then running commands on it
is exactly the machine-in-the-middle case. Key authentication is unaffected.

**`--tty` with `--tag` or `--json`.** Both capture the remote command's
output, which "force a TTY" sounds like it would fight with. In practice it
does not: pyssh sends a single `-t`, and ssh silently declines to allocate one
whenever its own stdin is not a real terminal — which is exactly the case
here, since the output is being captured rather than connected to one. The
remote command runs exactly as it would without `--tty`; ssh only adds a line
to its own stderr ("Pseudo-terminal will not be allocated because stdin is
not a terminal"), which pyssh does not surface unless `-v` is given. (This
was confirmed against a live ssh session, comparing plain, `-t` and `-tt`: only
`-tt` — which pyssh never sends — actually forces the remote pty and would
risk mixing pty-formatted output into a captured stream.)

## `clipboard`

Relays clipboard text through a remote host. Not a real remote GUI
clipboard: `push` and `pull` move a plain text file kept at
`~/.cache/pytoolbox/clipboard` on the remote side, so it works on any host
you can SSH into, headless or not -- and doubles as a way to move text
between two machines that share a host but not a clipboard.

```shell
pyssh clipboard push prod   # send the local clipboard to prod
pyssh clipboard pull prod   # write prod's stored clipboard to the local clipboard
```

Reads and writes the local clipboard with the same cross-platform helper
`pystr` uses (Termux, Linux/Wayland, Linux/X11, macOS, Windows). `pull`
reports a clear error, naming the `push` that would fix it, when nothing has
been stored on the host yet.

**Host keys.** When a password is used, `clipboard` refuses to connect to a
host that is not already in `~/.ssh/known_hosts`, and prints the command
that fixes it. Key authentication is unaffected.

## `status` and `stop`

Background tunnels record their state under `$XDG_RUNTIME_DIR/pytoolbox`.
Entries whose processes have died are pruned automatically.

```shell
pyssh status
pyssh status --json
pyssh stop tunnel-9998
pyssh stop --all
```

```
name         | kind   | socks                    | server              | pids  | uptime
-------------+--------+--------------------------+---------------------+-------+-------
tunnel-9998  | tunnel | socks5://127.0.0.1:9998  | me@vps.example.com  | 40312 | 12m 3s
```

## `sync`

One-way by default, wrapping `rsync -azP -e "ssh ..."`. Add `--two-way` to
compare both directories and sync newer files in either direction.

```shell
pyssh sync -s ./site -d me@vps:/srv/site -p 22
pyssh sync -s ./site -d prod:/srv/site
pyssh sync -s ./site -d me@vps:2222:/srv/site
pyssh sync -s ./photos -d me@vps:/srv/pics --match '*.{jpg,png}'
pyssh sync -s ./repo -d me@vps:/srv/repo --gitignore -e '.git'
pyssh sync -s ./site -d me@vps:/srv/site --mirror --dry-run
pyssh sync -s ./site -d prod:/srv/site --two-way --dry-run
pyssh sync -s ./site -d prod:/srv/site --two-way --missing copy
pyssh sync -s me@vps:/srv/site -d ./backup --bwlimit 500k --no-compress
pyssh sync -s a.txt -s b.txt -s './photos/*.jpg' -d me@vps:/srv/
```

`-s/--source` is repeatable and accepts files or directories, so several can
be transferred to one destination in a single rsync invocation. A local
source containing `*`, `?` or `[` is expanded with Python's own glob before
rsync runs (quote it, so your shell doesn't expand it first) — a glob source
matching nothing is an error rather than a silent no-op. A remote source's
glob (`me@vps:/srv/*.jpg`) is left untouched; rsync and the remote shell
resolve that themselves.

Either side may be `[user[:password]@]host[:port]:/path`. A host from
`~/.ssh/config` works as `host:/path`; its `User`, `Port`, identity and
`ProxyJump` are left to ssh. An explicit port can be written in the target
(`me@host:2222:/srv` or `prod:2222:/srv`) or passed once with `-p/--ssh-port`;
when neither is given, no `-p` is sent, so a configured `Port` is honored.
Inline `user:password@host:/path` routes through `sshpass` exactly as the
tunnel commands do. Only one of the sources or the destination may carry a
password, and all sources plus the destination must point at the same host;
rsync opens a single SSH connection.

**Host keys.** When a password is used — inline or stored — `sync` refuses
to connect to a host that is not already in `~/.ssh/known_hosts`, and prints
the command that fixes it. A config host is resolved through `ssh -G` first,
so known_hosts is checked against its real hostname and port. Key
authentication is unaffected.

### Two-way sync

```shell
pyssh sync -s ./site -d prod:/srv/site --two-way --dry-run
pyssh sync -s ./site -d prod:/srv/site --two-way
```

`--two-way` (alias `--bidirectional`) needs exactly one source and one
destination directory; their contents are matched one-to-one. It first runs
two rsync dry-runs (source → destination and destination → source) using the
same filters and comparison options as a normal sync:

- **Newer wins.** A newer file on either side replaces the older copy on the
  other side.
- **Equal timestamps are left alone.** If both sides differ but have the same
  modification time, the path is reported as a conflict and neither copy is
  overwritten.
- **One-sided files are asked about.** A file present on only one side is
  listed, and you choose to copy it to the other side, delete it from the side
  where it exists, or skip it. With `--missing copy|delete|skip` you can make
  that choice up front for every one-sided file; `--missing ask` (the default)
  prompts once per file in an interactive terminal. `-y/--yes` confirms the
  summary delete prompt but never chooses copy/delete for you.
- **Dry-run shows the plan.** `--dry-run` prints would-copy, would-delete,
  conflict and unresolved-ask lines without prompting or changing anything.
- **Only chosen actions run.** Transfers use explicit file lists in each
  direction, and deletions touch only the files you selected.

`--delete`, `--mirror`, `--existing`, `--ignore-existing` and `--files-from`
are one-way options and are rejected together with `--two-way`. Deletions
still ask for one final confirmation unless `-y/--yes` is passed.

### Patterns

Patterns are **shell globs, not regex**:

| | |
| --- | --- |
| `*` | any characters, stops at `/` |
| `**` | any characters, crosses `/` |
| `?` | one character, not `/` |
| `[a-z]`, `[!0-9]` | character class |
| `foo/` | directories only |
| `\*` | a literal asterisk |

Two rules decide what a pattern applies to:

- **No slash → matches the basename, at any depth.** `--match '*.jpg'` finds
  `photos/2024/a.jpg`.
- **A slash anywhere → matches the path from the transfer root**, and a leading
  `/` anchors it there (not at the filesystem root). `--match 'src/*.js'` is one
  level down; `--match '**/*.js'` is any depth.

`{a,b}` is expanded before rsync sees it, because rsync has no brace expansion
of its own and a quoted `*.{jpg,png}` would silently match nothing. For the same
reason, a regex-shaped pattern is rejected with a suggestion rather than
transferring zero files:

```console
$ pyssh sync -s ./site -d ./backup -e '.*\.log$'
Error: '.*\.log$' looks like a regex. rsync matches shell globs, so this would
silently match nothing -- did you mean '*.log'? Pass --raw-patterns to send it
through unchanged.
```

`--raw-patterns` turns off both behaviours and gives verbatim rsync semantics.

### Rule order

rsync applies filter rules first-match-wins, so the order is fixed rather than
following the order you type:

```
--exclude          -e, then --exclude-from lines
--filter           --gitignore
--include '*/'     \
--include <match>  |  only when --match/--match-from is used
--exclude '*'      /
--prune-empty-dirs
```

Excludes therefore always beat matches: `-e node_modules --match '*.js'` skips
`node_modules` even though its files match. The `--include '*/'` rule is what
makes rsync descend into subdirectories at all, and `--prune-empty-dirs` clears
the empty skeleton it would otherwise leave behind.

### Options

**Matching and filtering**

| Option | Meaning |
| --- | --- |
| `--match GLOB` | Transfer *only* files matching GLOB, at any depth. Repeatable |
| `-e, --exclude GLOB` | Skip files matching GLOB. Repeatable, applied before `--match` |
| `--match-from FILE` | Read `--match` patterns from a file, one per line |
| `--exclude-from FILE` | Read `--exclude` patterns from a file, one per line |
| `--gitignore` | Honour `.gitignore` files in the tree |
| `--files-from FILE` | Transfer exactly the listed paths |
| `--min-size`, `--max-size` | Skip files below/above a size, e.g. `1k`, `10m` |
| `--raw-patterns` | Pass patterns to rsync verbatim |

In pattern files, blank lines and lines starting with `#` or `;` are ignored.
`--files-from` cannot be combined with `--match` or `--gitignore`, and does not
recurse into directories named in the list.

**Mode and safety**

| Option | Meaning |
| --- | --- |
| `--two-way`, `--bidirectional` | Compare both directories; newer files win on either side |
| `--missing ask\|copy\|delete\|skip` | How `--two-way` handles files present on only one side |
| `--delete` | Delete destination files missing from the source (one-way) |
| `--mirror` | `--delete` plus `--delete-excluded` (one-way) |
| `--backup-dir DIR` | Move deleted and overwritten files here instead of losing them |
| `--stats` | Print rsync's transfer summary |
| `-n, --dry-run` | Show the plan; in `--two-way` mode list every planned action |
| `-y, --yes` | Skip the deletion confirmation prompt |

`--delete` and `--mirror` ask before running, naming the destination; two-way
deletions ask once before applying the selected deletes. A non-interactive
session (pipe, cron, CI) takes the safe answer and aborts, so pass `-y` when
you mean it; for two-way missing files, pass `--missing copy|delete|skip` too.
`--dry-run` never prompts or changes anything.

Empty directories are not part of the two-way comparison; parent directories
needed by transferred files are created automatically.

Note that `--mirror` together with `--match` deletes everything at the
destination that does not match the pattern — consistent, and the reason the
prompt exists. A relative `--backup-dir` resolves against the destination
directory, which is rsync's own rule.

**Transport**

| Option | Meaning |
| --- | --- |
| `-p, --ssh-port` | Remote SSH port; omit to use `~/.ssh/config`'s `Port` (or 22) |
| `--identity` | Private key file |
| `-o, --ssh-option` | Extra `ssh -o` option, repeatable |
| `--bwlimit RATE` | Cap the transfer rate, e.g. `500k` |
| `--no-compress` | Drop the `z` from `-azP` |
| `--sudo` | Run rsync as root remotely; needs passwordless sudo there |

Compression costs CPU to save bandwidth. On a LAN, or for video, images and
archives that are already compressed, `--no-compress` is usually faster.

**Comparison**

| Option | Meaning |
| --- | --- |
| `-i, --ignore-existing` | Never touch files already at the destination |
| `--existing` | Update only files already there; never create new ones |
| `-c, --checksum` | Compare by contents rather than size and timestamp |
| `--size-only` | Treat equal-sized files as identical |

Without `--ignore-existing`, `--update` is used: only newer source files are
transferred.

Combinations that would cancel each other out — `--checksum` with
`--size-only`, `--existing` with `--ignore-existing` — are rejected up front
instead of being handed to rsync.

## `keygen`, `copy-id` and `check`

Two commands take a host from password authentication to key authentication,
which is what every "no usable keyring" message points at.

```shell
pyssh keygen prod                 # ed25519 by default, prints the config lines
pyssh copy-id prod                # installs the public key on the server
pyssh check prod                  # confirms it worked
pyssh secret rm prod              # and the password is no longer needed
```

`copy-id` uses `ssh-copy-id` when it is installed and falls back to appending
the key over ssh when it is not — Termux's OpenSSH does not ship it. `check`
runs with `BatchMode=yes`, so a host that would prompt is reported as
unreachable rather than hanging, and a changed host key gets the
`ssh-keygen -R` line that fixes it.

## Termux

```shell
pkg install openssh rsync
pkg install sshpass     # only if you use password authentication
```

Everything else works unchanged. Key authentication is strongly preferred on a
shared device.
