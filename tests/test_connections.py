"""Held logins: one-time codes asked once, idle targets closed, dead logins replaced, terminals reuse."""
import time

from fixture import BACKUP, JUMP, PRIMARY, FakeNetwork, Results, make_sandbox, pump, start_app, wait_idle

import app as app_module

results = Results("connections")
root, app = start_app(make_sandbox("connections"))
network = FakeNetwork(app.ssh, otp_host=JUMP)
asked = []
answers = []
app_module.ask_secret = lambda *a, **k: asked.append(a[2]) or answers.pop(0)
import run_flow  # noqa: E402

run_flow.ask_secret = app_module.ask_secret
short = next(book for book in app.books if book.stem == "Kort")


def run_short(hosts):
    asked.clear()
    network.logins.clear()
    app.host_list.selection_set(hosts)
    app.book_list.selection_set(str(short))
    app.show_book()
    app.run("book")
    wait_idle(root, app)
    return [app.run_list.item(row, "values")[0] for row in app.run_list.get_children()]


answers[:] = ["111111"]
statuses = run_short((PRIMARY, BACKUP))
results.check("one code for two servers behind the jump host", len(asked) == 1 and statuses == ["Godkänd", "Godkänd"],
              (asked, statuses))
results.check("jump host logged in once", network.logins.count(JUMP) == 1, network.logins)
results.check("jump host and targets stay logged in", app.ssh.pool.held() == {JUMP, PRIMARY, BACKUP},
              app.ssh.pool.held())

statuses = run_short((PRIMARY, BACKUP))
results.check("next run reuses every login, no prompt", not asked and not network.logins and statuses == ["Godkänd"] * 2,
              (asked, network.logins, statuses))

# Idle: run targets close after the limit, jump hosts stay.
later = time.monotonic() + app.ssh.pool.IDLE_LIMIT + 1
closed = app.ssh.pool.expire_idle(now=later)
results.check("idle run targets closed", set(closed) == {PRIMARY, BACKUP}, closed)
results.check("jump host kept when idle", app.ssh.pool.held() == {JUMP}, app.ssh.pool.held())
statuses = run_short((PRIMARY,))
results.check("after idle close: target logs in again, no new code", statuses == ["Godkänd"] and not asked
              and network.logins == [PRIMARY], (statuses, asked, network.logins))

# A held login that died (sleep, VPN drop) is replaced once instead of failing the cell.
network.transports[PRIMARY][-1].broken = True
statuses = run_short((PRIMARY,))
results.check("dead held login replaced automatically", statuses == ["Godkänd"] and network.logins == [PRIMARY],
              (statuses, network.logins))

# A terminal to a held server borrows the login: no new login, and it is not expired while in use.
network.logins.clear()
chain = app_module.route(app.effective_hosts, PRIMARY)
with app.ssh.connect(chain, lambda *a: None) as client:
    results.check("terminal reuses held login", network.logins == [] and client.get_transport().is_active(),
                  network.logins)
    results.check("borrowed login is not closed as idle",
                  PRIMARY not in app.ssh.pool.expire_idle(now=time.monotonic() + app.ssh.pool.IDLE_LIMIT + 1))
results.check("login still held after the terminal closes", PRIMARY in app.ssh.pool.held(), app.ssh.pool.held())

# Explicit disconnect of the jump host closes everything through it; the next run asks for a new code.
app.disconnect_host(JUMP)
pump(root, 0.2)
results.check("disconnecting the jump host closes all through it", not app.ssh.pool.held(), app.ssh.pool.held())
answers[:] = ["222222"]
statuses = run_short((PRIMARY,))
results.check("after disconnect a new code is asked", len(asked) == 1 and statuses == ["Godkänd"], (asked, statuses))

# Wrong code fails that cell only; Cancel stops asking for the rest of the run.
app.ssh.pool.close_all()
answers[:] = ["999999", "333333"]
statuses = run_short((PRIMARY, BACKUP))
results.check("wrong code: that cell fails, the next asks again", statuses == ["SSH-fel", "Godkänd"] and len(asked) == 2,
              (statuses, asked))
app.ssh.pool.close_all()
answers[:] = [None]
statuses = run_short((PRIMARY, BACKUP))
results.check("cancel asks once and marks the run Avbruten", statuses == ["Avbruten", "Avbruten"] and len(asked) == 1,
              (statuses, asked))
results.check("no errors", not app.errors, app.errors)
root.destroy()
results.finish()
