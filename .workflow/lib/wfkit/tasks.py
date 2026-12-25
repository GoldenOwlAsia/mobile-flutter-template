"""Card lifecycle commands. Every transition is validated against the folded state, then appended as one event."""
from . import core, plans
from .core import WfError

ALLOWED_FROM = {
    "start": ("TODO", "REWORK", "DEFERRED"),
    "red": ("RUNNING",),
    "done": ("RUNNING", "RED"),
    "accept": ("REVIEW",),
    "rework": ("REVIEW",),
    "block": ("TODO", "RUNNING", "RED", "REVIEW", "REWORK"),
    "reset": ("BLOCKED", "RUNNING", "RED", "REVIEW", "REWORK"),
    "defer": ("TODO", "REWORK", "DEFERRED"),
}
EVENT = {"start": "card.started", "red": "card.red", "done": "card.done", "accept": "card.accepted",
         "rework": "card.rework", "block": "card.blocked", "reset": "card.reset",
         "defer": "card.deferred"}


def transition(root, cfg, plan_ref, card_id, action, agent=None, msg="", workspace=None, session=None, by=None,
               release=False):
    plan_dir = plans.resolve(root, plan_ref)
    st = plans.state(root, cfg, plan_dir)
    card_id = card_id.upper()
    go = core.go_active(root, st["id"]) if st["state"] in ("DRAFT", "CHANGED") else None
    if st["state"] in ("DRAFT", "CHANGED") and not go:
        why = "not approved yet" if st["state"] == "DRAFT" else "changed after approval (re-approval needed)"
        raise WfError("plan %s is %s — a human runs: wf approve %s" % (st["id"], why, st["id"]), 3)
    if st["state"] == "CLOSED":
        raise WfError("plan %s is closed" % st["id"], 3)
    card = st["cards"].get(card_id)
    if not card:
        raise WfError("plan %s has no card %s (cards: %s)" % (st["id"], card_id, ", ".join(st["order"])))
    if card["status"] not in ALLOWED_FROM[action]:
        hint = {"start": "it is %s" % card["status"], "done": "start it first (wf task start)",
                "accept": "it is not waiting for review", "rework": "it is not waiting for review"}.get(action, "")
        raise WfError("cannot %s %s: status is %s%s" % (action, card_id, card["status"], (" — " + hint) if hint else ""), 3)
    if action == "start":
        missing = [d for d in card["deps"] if not plans.dep_met(st, d)]
        if missing:
            held = [d for d in missing if st["cards"][d]["status"] == "DEFERRED"]
            raise WfError("cannot start %s: waiting for %s to be accepted%s" % (
                card_id, ", ".join(missing), ("; %s deferred without releasing dependents — if the plan allows it: "
                                              "wf task defer <id> <card> --release-dependents --msg \"<rule>\"" % ", ".join(held))
                if held else ""), 3)
        planned = card["planned_agent"]
        if planned == "human" and (agent or "human") != "human":
            raise WfError("%s is a human-only card (Agent: human)" % card_id, 3)
    if action in ("block", "rework", "defer") and not msg:
        raise WfError("%s needs --msg with the reason" % action)
    data = {"go": True} if go else {}
    if release and action == "defer":
        data["release"] = True
    if workspace:
        data["workspace"] = workspace
    if session:
        data["session"] = session
    by = by or core.git_user(root)
    core.append_jsonl(plans.activity_file(plan_dir),
                      plans.event(st["id"], EVENT[action], card=card_id, agent=agent or card["agent"], by=by,
                                  msg=msg, data=data))
    after = plans.state(root, cfg, plan_dir)
    c = after["cards"][card_id]
    if action == "rework" and c["status"] == "BLOCKED":
        core.append_jsonl(plans.activity_file(plan_dir),
                          plans.event(st["id"], "card.blocked", card=card_id, agent=c["agent"], by=by,
                                      msg="%d attempts used — stop and ask a human (no 4th try)" % c["attempts"]))
        after = plans.state(root, cfg, plan_dir)
    return after


def note(root, plan_ref, msg, card=None, agent=None, by=None, to=None, frm=None):
    plan_dir = plans.resolve(root, plan_ref)
    pid = plans.load(plan_dir)["id"]
    data = {k: v for k, v in (("to", to), ("from", frm)) if v}
    core.append_jsonl(plans.activity_file(plan_dir), plans.event(pid, "lane.request" if to else "note",
                                                                card=card.upper() if card else None, agent=agent,
                                                                by=by or core.git_user(root), msg=msg, data=data))


def close(root, plan_ref, msg, by=None, reopen=False):
    plan_dir = plans.resolve(root, plan_ref)
    pid = plans.load(plan_dir)["id"]
    core.append_jsonl(plans.activity_file(plan_dir),
                      plans.event(pid, "plan.reopened" if reopen else "plan.closed", by=by or core.git_user(root), msg=msg))
