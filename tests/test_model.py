import pytest

from trireme.model import Change, Main, MutationNotAllowed, RepoState


def fetch_repo() -> RepoState:
    """utils.fetch is called by cli.main; client.get exists but doesn't call it yet."""
    return RepoState(
        versions={"utils.fetch": 0, "cli.main": 0, "client.get": 0},
        edges={("cli.main", "utils.fetch"): 0},
    )


def rename_fetch(base: RepoState, change_id: str = "B") -> Change:
    callers = base.callers_of("utils.fetch")
    return Change(
        id=change_id, task_id="tB", agent=1, base=base.seq,
        writes=tuple(sorted({"utils.fetch", *callers})),
        api_changes=("utils.fetch",),
        updated_edges=tuple((c, "utils.fetch") for c in callers),
    )


def add_fetch_call(base: RepoState, change_id: str = "A") -> Change:
    return Change(
        id=change_id, task_id="tA", agent=0, base=base.seq,
        writes=("client.get",),
        new_edges=(("client.get", "utils.fetch", base.versions["utils.fetch"]),),
    )


def test_fetch_rename_scenario_merges_cleanly_but_breaks_main():
    """Design doc section 2: both changes are fine alone, merge cleanly, and break main together."""
    base = fetch_repo()
    a = add_fetch_call(base)
    b = rename_fetch(base)

    alone_a, alone_b = base.copy(), base.copy()
    alone_a.apply(a, 1)
    alone_b.apply(b, 1)
    assert alone_a.healthy() and alone_b.healthy()

    main = base.copy()
    main.apply(b, 1)  # B lands first
    assert main.conflicts(a) == []  # no textual conflict: different lines
    main.apply(a, 2)
    assert not main.healthy()
    assert main.broken_edges() == [("client.get", "utils.fetch")]


def test_textual_conflict_when_main_changed_a_written_region_after_base():
    base = fetch_repo()
    first = Change(id="X", task_id="t1", agent=0, base=0, writes=("cli.main",))
    second = Change(id="Y", task_id="t2", agent=1, base=0, writes=("cli.main",))
    main = base.copy()
    main.apply(first, 1)
    assert main.conflicts(second) == ["cli.main"]
    rebased = Change(id="Y2", task_id="t2", agent=1, base=1, writes=("cli.main",))
    assert main.conflicts(rebased) == []


def test_rename_updates_the_callers_it_knew_about():
    base = fetch_repo()
    main = base.copy()
    main.apply(rename_fetch(base), 1)
    assert main.healthy()
    assert main.versions["utils.fetch"] == 1
    assert main.edges[("cli.main", "utils.fetch")] == 1


def test_defective_change_makes_main_unhealthy():
    main = fetch_repo()
    main.apply(Change(id="D", task_id="t", agent=0, base=0, writes=("client.get",), defective=True), 1)
    assert not main.healthy()


def test_revert_restores_health_and_marks_regions_touched():
    base = fetch_repo()
    main = Main(base)
    b = rename_fetch(base)
    a = add_fetch_call(base)
    main._unlocked = True
    main.land(b)
    main.land(a)
    assert not main.state().healthy()
    seq = main.revert("A")
    main._unlocked = False
    assert main.state().healthy()
    assert main.state().touched["client.get"] == seq
    assert not main.is_landed("A") and main.is_landed("B")


def test_build_leaves_out_reverted_changes_from_earlier_prefixes():
    base = fetch_repo()
    main = Main(base)
    b, a = rename_fetch(base), add_fetch_call(base)
    main._unlocked = True
    main.land(b)
    main.land(a)
    main.revert("A")
    main._unlocked = False
    assert main.build(2).healthy()  # A is excluded even though it was on main at seq 2


def test_main_refuses_changes_from_outside_the_engine():
    main = Main(fetch_repo())
    with pytest.raises(MutationNotAllowed):
        main.land(add_fetch_call(fetch_repo()))


def test_change_json_round_trip():
    c = rename_fetch(fetch_repo())
    assert Change.from_json(c.to_json()) == c
