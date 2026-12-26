"""Assemble every check into one Markdown report, a terminal summary, and a shareable summary."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date

from . import behavior, broken, budget, overlap, usage
from .config import Config
from .i18n import T
from .inventory import Root, Skill
from .turns import Turn
from .visibility import LocalVisibility

KINDS = ["dead-link", "frontmatter", "diverged", "deprecated-root", "dead-path", "missing-tool", "known"]
HIGH = {"dead-link", "frontmatter", "diverged", "deprecated-root"}
TIERS = ["active", "low", "dormant-critical", "unused"]


@dataclass
class Inputs:
    skills: dict[str, Skill]
    roots: list[Root]
    turns: list[Turn]
    sessions: list
    since_days: int
    budget_chars: int
    context_tokens: int
    config: Config
    lang: str = "en"
    show_examples: bool = False
    overlap_threshold: float = 0.32
    local_visibility: LocalVisibility | None = None


@dataclass
class Result:
    markdown: str
    terminal: str
    data: dict


def build(inp: Inputs) -> Result:
    t = T(inp.lang)
    sep = t.list_sep()
    skills, turns = inp.skills, inp.turns
    use = usage.aggregate(inp.sessions)
    auto = [s for s in inp.sessions if s.automated]
    findings = broken.check(skills, inp.roots, inp.config)
    clusters = overlap.find(skills, inp.overlap_threshold)
    observed = {k: v for k, v in behavior.missed(skills, turns).items() if k in skills}
    misses: dict[str, list[behavior.Miss]] = {}
    visibility_matches: dict[tuple[str, str], list[behavior.Miss]] = {}
    local = inp.local_visibility
    modes = local.modes_for_skills(skills) if local else {}
    for name, items in observed.items():
        mode, same_description = modes.get(name, ("", False))
        for miss in items:
            if local and mode and local.limits(mode, same_description, miss):
                visibility_matches.setdefault((name, mode), []).append(miss)
            else:
                misses.setdefault(name, []).append(miss)
    uses = {k: (use[k].uses if k in use else 0) for k in skills}
    # Only Claude invocations determine the Claude listing's drop order.
    # Combined counts remain the report's overall usage totals.
    claude_uses = {k: u.by_runtime.get("claude", 0) for k, u in use.items()}
    budgets = budget.analyze(skills, claude_uses, inp.budget_chars)
    fat = budget.fattest(skills)
    # Only skills visible to Claude can relieve its listing-budget pressure.
    claude_fat = budget.fattest({k: s for k, s in skills.items() if "claude" in s.runtimes})
    # Silent matches measured 0/6 in a hand check, so they stay out of tiers, totals and actions.
    tiers = {k: usage.tier(s, use.get(k)) for k, s in skills.items()}
    effects = behavior.effect(turns)
    cands = behavior.mine(skills, turns)
    sided = usage.one_sided(skills, use)
    gaps = [c for c in cands if c.covered_by]
    split = {k: (use[k].by_runtime.get("claude", 0), use[k].by_runtime.get("codex", 0)) if k in use else (0, 0)
             for k in skills}

    claude_budget = next(b for b in budgets if b.runtime == "claude")
    big_chars = int(1_000_000 * 0.01 * 4)  # the same rule for a 1M-token window
    big_budget = next(b for b in budget.analyze(skills, claude_uses, big_chars) if b.runtime == "claude")
    in_cluster = {m for c in clusters for m in c.members}
    archive = sorted(k for k, v in tiers.items() if v == "unused" and k not in in_cluster)
    hi = [f for f in findings if f.kind in HIGH]
    root_counts = Counter(r for s in skills.values() for r in set(s.roots))

    dropped = len(claude_budget.dropped)
    if claude_budget.remaining_over_budget:
        budget_glance = t("row_fat_names_over", dropped=dropped, over=claude_budget.remaining_over_budget)
    elif dropped:
        budget_glance = t("row_fat", fat=len(claude_fat), chars=budget.FAT_CHARS, dropped=dropped)
    else:
        budget_glance = t("row_fat_none", ctx=inp.context_tokens)

    glance = [
        t("glance_head"),
        t("row_broken", hi=len(hi), total=len(findings)),
        t("row_overlap", n=len(clusters)),
        t("row_gaps", n=len(gaps)),
        t("row_sided", n=len(sided)),
        t("row_unused", n=sum(1 for v in tiers.values() if v == "unused")),
        budget_glance,
    ]

    acts = []
    per_skill: dict[str, list] = {}
    for f in hi:
        per_skill.setdefault(f.skill, []).append(f)
    for name, fs in per_skill.items():
        kinds = Counter(t("kind." + f.kind)[0] for f in fs)
        what = sep.join(f"{k}{' ×' + str(n) if n > 1 else ''}" for k, n in kinds.items())
        acts.append(t("act_fix", name=name, what=what, fix=fs[0].fix(t)))
    for c in gaps:
        acts.append(t("act_cover", name=c.covered_by, n=len(c.turns)))
    for c in clusters[:8]:
        ranked = sorted(c.members, key=lambda m: -uses.get(m, 0))
        members = " / ".join(f"`{m}`({uses.get(m, 0)})" for m in ranked)
        acts.append(t("act_merge", members=members, keep=ranked[0]))
    for o in sided:
        key = "act_sided" if not o.shared else ("act_sided_hide" if o.idle_runtime == "claude" else "act_sided_keep")
        acts.append(t(key, name=o.skill, idle=t("rt." + o.idle_runtime), busy=t("rt." + o.busy_runtime),
                      n=o.busy_uses, roots=", ".join(o.removable)))
    if claude_budget.dropped:
        for name, n in claude_fat[:5]:
            acts.append(t("act_trim", name=name, n=n))
    if archive:
        acts.append(t("act_archive", names=", ".join(f"`{a}`" for a in archive)))

    L: list[str] = []
    w = L.append
    w(f"# {t('title', date=date.today().isoformat())}\n")
    w(t("scope", skills=len(skills), roots=", ".join(f"{k}={v}" for k, v in root_counts.items()),
        days=inp.since_days, sessions=len(inp.sessions), auto=len(auto), turns=len(turns)) + "\n")
    w(f"## {t('glance')}\n")
    w("\n".join(glance) + "\n")
    w(f"## {t('actions')}\n")
    w("\n".join(acts) or t("act_none"))
    w("")

    w(f"## {t('sec_broken')}\n")
    for kind in KINDS:
        items = [f for f in findings if f.kind == kind]
        if not items:
            continue
        label, conf = t("kind." + kind)
        w(f"### {t('group_head', label=label, n=len(items), conf=conf)}\n")
        for f in items:
            w(f"- `{f.skill}`: {f.detail(t)}" + (f" ({f.accepted_reason})" if kind == "known" else ""))
        w("")

    w(f"## {t('sec_overlap')}\n")
    w(t("overlap_note") + "\n")
    for c in clusters:
        w("- " + " / ".join(f"`{m}`({uses.get(m, 0)})" for m in c.members))
        for a, b, sim, terms in c.pairs[:3]:
            w(t("overlap_pair", a=a, b=b, sim=sim, terms=sep.join(terms)))
    w("")

    w(f"## {t('sec_sided')}\n")
    w(t("sided_note") + "\n")
    for o in sided:
        w(t("sided_line_shared" if o.shared else "sided_line", name=o.skill, idle=t("rt." + o.idle_runtime),
            busy=t("rt." + o.busy_runtime), n=o.busy_uses, roots=", ".join(o.removable)))
    if not sided:
        w(t("sided_none"))
    w("")

    w(f"## {t('sec_tiers')}\n")
    w(t("tiers_note") + "\n")
    for tier in TIERS:
        names = sorted((k for k, v in tiers.items() if v == tier), key=lambda k: -uses.get(k, 0))
        if names:
            w(f"- **{t('tier.' + tier)}** ({len(names)}): "
              + ", ".join(f"`{n}`" + (f"({split[n][0]}|{split[n][1]})" if uses.get(n) else "") for n in names))
    extra = sorted((k for k in use if k not in skills and use[k].uses >= 3), key=lambda k: -use[k].uses)
    if extra:
        w(t("tiers_extra", names=", ".join(f"`{k}`({use[k].uses})" for k in extra[:20])))
    w("")

    w(f"## {t('sec_budget')}\n")
    w(t("budget_note", ctx=inp.context_tokens, chars=inp.budget_chars) + "\n")
    w(t("budget_measure") + "\n")
    for b in budgets:
        line = t("budget_line", runtime=b.runtime, n=len(b.entries), total=b.total_chars)
        if b.runtime == "claude" and b.total_chars > b.budget_chars:
            line += t("budget_over", over=b.total_chars - b.budget_chars, dropped=len(b.dropped))
            if b.remaining_over_budget:
                line += t("budget_names_over", over=b.remaining_over_budget)
        w(line)
    big_line = t("budget_big", chars=big_chars, dropped=len(big_budget.dropped))
    if big_budget.remaining_over_budget:
        big_line += t("budget_names_over", over=big_budget.remaining_over_budget)
    w(big_line)
    if claude_budget.dropped:
        w("\n" + t("budget_dropped", ctx=inp.context_tokens,
                   names=", ".join(f"`{e.skill}`" for e in claude_budget.dropped)))
    if fat:
        w("\n" + t("budget_fat") + "\n")
        for name, n in fat:
            w(t("fat_line", name=name, n=n))
    w("")

    w(f"## {t('sec_effect')}\n")
    w(t("effect_note") + "\n")
    w(t("effect_head"))
    for e in effects[:15]:
        w(f"| `{e.skill}` | {e.runs} | {e.interrupted} | {e.corrected} | {e.bad_rate:.0%} |")
    w("")

    w(f"## {t('sec_mine')}\n")
    w(t("mine_note") + "\n")
    for c in cands[:10]:
        tag = t("mine_auto") if c.automated else ""
        if c.covered_by:
            tag += t("mine_covered", name=c.covered_by)
        w(t("mine_line", terms=sep.join(c.terms), sessions=c.sessions, n=len(c.turns), tag=tag))
        if inp.show_examples:
            for turn in c.turns[:3]:
                w(f"  - {turn.ts[:10]} {turn.session.runtime}: “{behavior.snippet(turn.text)}”")
    if not cands:
        w(t("mine_none"))
    elif not inp.show_examples:
        w("\n" + t("examples_hidden"))
    w("")

    w(f"## {t('sec_appendix_mute')}\n")
    w(t("appendix_note") + "\n")
    w(t("mute_note") + "\n")
    for k in sorted(misses, key=lambda k: -len(misses[k])):
        kinds = Counter(m.kind for m in misses[k])
        w(t("mute_line", name=k, tier=t("tier." + tiers[k]), n=len(misses[k]),
            kinds=", ".join(f"{a} {b}" for a, b in kinds.items())))
        if inp.show_examples:
            for m in misses[k][:3]:
                w(f"  - {m.turn.ts[:10]} {m.turn.session.runtime}: “{behavior.snippet(m.turn.text)}”")
    if visibility_matches:
        w("\n### " + t("local_visibility") + "\n")
        w(t("local_visibility_note") + "\n")
        for (name, mode), matches in sorted(visibility_matches.items()):
            kinds = Counter(m.kind for m in matches)
            w(t("local_visibility_line", name=name, mode=mode, n=len(matches),
                kinds=", ".join(f"{kind} {count}" for kind, count in kinds.items())))
            if inp.show_examples:
                for m in matches[:3]:
                    w(f"  - {m.turn.ts[:10]} {m.turn.session.runtime}: “{behavior.snippet(m.turn.text)}”")
    if (misses or visibility_matches) and not inp.show_examples:
        w("\n" + t("examples_hidden"))
    w("")

    w(f"## {t('sec_method')}\n")
    w("\n".join(t("method")))

    terminal = "\n".join([t("title", date=date.today().isoformat()), "", *glance, "", *(acts[:5] or [t("act_none")])])
    data = {
        "date": date.today().isoformat(),
        "window_days": inp.since_days,
        "skills": len(skills),
        "sessions": len(inp.sessions),
        "automated_sessions": len(auto),
        "typed_messages": len(turns),
        "findings": [{"skill": f.skill, "kind": f.kind, "code": f.code} for f in findings],
        "clusters": [c.members for c in clusters],
        "missed": {k: len(v) for k, v in observed.items()},
        "tiers": tiers,
        "uses": uses,
        "uses_by_runtime": {k: {"claude": c, "codex": x} for k, (c, x) in split.items()},
        "one_sided": [{"skill": o.skill, "idle": o.idle_runtime, "busy": o.busy_runtime, "uses": o.busy_uses,
                       "removable": o.removable, "shared": o.shared} for o in sided],
        "budget": [{"runtime": b.runtime, "skills": len(b.entries), "total_chars": b.total_chars,
                    "budget_chars": b.budget_chars, "dropped": [e.skill for e in b.dropped]} for b in budgets],
        "effects": [{"skill": e.skill, "runs": e.runs, "interrupted": e.interrupted, "corrected": e.corrected}
                    for e in effects],
        "candidates": [{"sessions": c.sessions, "requests": len(c.turns), "covered_by": c.covered_by} for c in cands],
    }
    if visibility_matches:
        data["current_claude_local_visibility"] = [
            {"skill": name, "mode": mode, "named": sum(m.kind == "named" for m in matches),
             "similar": sum(m.kind == "similar" for m in matches)}
            for (name, mode), matches in sorted(visibility_matches.items())
        ]
    return Result("\n".join(L) + "\n", terminal + "\n", data)


def anonymize(data: dict) -> dict:
    """Replace every skill name with a stable placeholder so the summary can be shared."""
    names: dict[str, str] = {}

    def alias(name: str) -> str:
        if name not in names:
            names[name] = f"skill-{len(names) + 1:03d}"
        return names[name]

    out = dict(data)
    out["findings"] = [{**f, "skill": alias(f["skill"])} for f in data["findings"]]
    out["clusters"] = [[alias(m) for m in c] for c in data["clusters"]]
    out["missed"] = {alias(k): v for k, v in data["missed"].items()}
    if "current_claude_local_visibility" in data:
        out["current_claude_local_visibility"] = [
            {**v, "skill": alias(v["skill"])} for v in data["current_claude_local_visibility"]
        ]
    out["tiers"] = {alias(k): v for k, v in data["tiers"].items()}
    out["uses"] = {alias(k): v for k, v in data["uses"].items()}
    out["uses_by_runtime"] = {alias(k): v for k, v in data.get("uses_by_runtime", {}).items()}
    out["one_sided"] = [{**o, "skill": alias(o["skill"])} for o in data.get("one_sided", [])]
    out["budget"] = [{**b, "dropped": [alias(s) for s in b["dropped"]]} for b in data["budget"]]
    out["effects"] = [{**e, "skill": alias(e["skill"])} for e in data["effects"]]
    out["candidates"] = [{**c, "covered_by": alias(c["covered_by"]) if c.get("covered_by") else ""}
                         for c in data.get("candidates", [])]
    return out
