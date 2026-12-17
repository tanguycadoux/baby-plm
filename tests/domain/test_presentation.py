"""Tests for the presentation order of operations."""

from itertools import pairwise

import pytest

from baby_plm.domain import (
    Dependency,
    Operation,
    OperationId,
    Position,
    PresentationCycleError,
    PresentationStep,
    PresentationStrategy,
    Project,
    presentation_order,
)

BY_BRANCH = PresentationStrategy.BY_BRANCH
BY_LEVEL = PresentationStrategy.BY_LEVEL


class Routing:
    """Small builder: operations named by label, placed and linked."""

    def __init__(self) -> None:
        self.project = Project("Frame")
        self.ids: dict[str, OperationId] = {}

    def add(
        self, label: str, x: float | None = None, y: float = 0.0, parent: str = ""
    ) -> "Routing":
        operation = Operation(label)
        position = None if x is None else Position(x, y)
        parent_id = self.ids[parent] if parent else None
        self.project.add_operation(operation, position, parent=parent_id)
        self.ids[label] = operation.id
        return self

    def link(self, *labels: str) -> "Routing":
        for upstream, downstream in pairwise(labels):
            self.project.add_dependency(
                Dependency(self.ids[upstream], self.ids[downstream])
            )
        return self

    def labels(self, steps: tuple[PresentationStep, ...]) -> list[str]:
        """Steps as text: labels of a step joined by '+'."""
        names = {v: k for k, v in self.ids.items()}
        return ["+".join(names[o] for o in step.operation_ids) for step in steps]

    def order(
        self,
        strategy: PresentationStrategy,
        positions: dict[str, Position] | None = None,
    ) -> list[str]:
        places = (
            None
            if positions is None
            else {self.ids[k]: v for k, v in positions.items()}
        )
        return self.labels(presentation_order(self.project, strategy, places))


def fork_and_join() -> Routing:
    """A -> (B -> C) and (D) -> E, branch B above D."""
    routing = (
        Routing()
        .add("A", 0)
        .add("D", 1, 1)
        .add("B", 1, 0)
        .add("C", 2, 0)
        .add("E", 3, 0)
    )
    return routing.link("A", "B", "C", "E").link("A", "D", "E")


# Trivial projects


@pytest.mark.parametrize("strategy", list(PresentationStrategy))
def test_empty_project_has_no_step(strategy: PresentationStrategy) -> None:
    assert presentation_order(Project("Empty"), strategy) == ()


def test_simple_chain_follows_dependencies() -> None:
    routing = Routing().add("C", 0).add("B", 1).add("A", 2).link("A", "B", "C")

    assert routing.order(BY_BRANCH) == ["A", "B", "C"]
    assert routing.order(BY_LEVEL) == ["A", "B", "C"]


# Parallel branches


def test_by_branch_unrolls_each_branch_up_to_its_junction() -> None:
    routing = fork_and_join()

    assert routing.order(BY_BRANCH) == ["A", "B", "C", "D", "E"]


def test_by_level_groups_operations_ready_together() -> None:
    routing = fork_and_join()

    assert routing.order(BY_LEVEL) == ["A", "B+D", "C", "E"]


def test_branches_follow_the_node_view_top_to_bottom() -> None:
    routing = fork_and_join()
    swapped = {
        "A": Position(0, 0),
        "B": Position(1, 1),
        "C": Position(2, 1),
        "D": Position(1, 0),
        "E": Position(3, 0),
    }

    assert routing.order(BY_BRANCH, swapped) == ["A", "D", "B", "C", "E"]
    assert routing.order(BY_LEVEL, swapped) == ["A", "D+B", "C", "E"]


def test_left_comes_before_top() -> None:
    routing = Routing().add("Low", 0, 5).add("High", 1, 0)

    assert routing.order(BY_LEVEL) == ["Low+High"]


def test_by_branch_resumes_the_latest_open_branch() -> None:
    # Once X1 waits at junction J, its sibling X2 comes before the
    # unrelated source S, even though S is further left.
    routing = (
        Routing()
        .add("X", 0)
        .add("S", 0.5, 10)
        .add("X1", 2, 0)
        .add("X2", 2, 1)
        .add("J", 3)
        .add("T", 4, 10)
    )
    routing.link("X", "X1", "J").link("X", "X2", "J").link("S", "T")

    assert routing.order(BY_BRANCH) == ["X", "X1", "X2", "J", "S", "T"]


def test_multiple_junctions() -> None:
    routing = (
        Routing()
        .add("A", 0, 0)
        .add("B", 0, 1)
        .add("C", 0, 2)
        .add("J1", 1, 0)
        .add("J2", 2, 0)
    )
    routing.link("A", "J1", "J2").link("B", "J1").link("C", "J2")

    assert routing.order(BY_BRANCH) == ["A", "B", "J1", "C", "J2"]
    assert routing.order(BY_LEVEL) == ["A+B+C", "J1", "J2"]


def test_isolated_operations_are_presented() -> None:
    routing = Routing().add("A", 0).add("B", 1).add("Alone", 0, 5).link("A", "B")

    assert routing.order(BY_BRANCH) == ["A", "B", "Alone"]
    assert routing.order(BY_LEVEL) == ["A+Alone", "B"]


def test_unplaced_operations_come_last_in_insertion_order() -> None:
    routing = Routing().add("First").add("Placed", 9).add("Second")

    assert routing.order(BY_LEVEL) == ["Placed+First+Second"]


def test_every_operation_comes_after_its_predecessors() -> None:
    routing = fork_and_join()
    routing.add("F", 0, 9).link("C", "F").link("F", "E")

    for strategy in PresentationStrategy:
        order = [o for step in routing.order(strategy) for o in step.split("+")]
        for dependency in routing.project.dependencies:
            names = {v: k for k, v in routing.ids.items()}
            assert order.index(names[dependency.upstream]) < order.index(
                names[dependency.downstream]
            )


# Groups


def grouped() -> Routing:
    """A -> G -> Z, G holding G1 -> G2."""
    routing = (
        Routing()
        .add("A", 0)
        .add("G", 1)
        .add("Z", 2)
        .add("G2", 1.5, parent="G")
        .add("G1", 1.2, parent="G")
    )
    return routing.link("A", "G", "Z").link("G1", "G2")


def test_group_is_introduced_then_its_content_follows() -> None:
    routing = grouped()

    assert routing.order(BY_BRANCH) == ["A", "G", "G1", "G2", "Z"]
    assert routing.order(BY_LEVEL) == ["A", "G", "G1", "G2", "Z"]


def test_steps_carry_their_enclosing_groups() -> None:
    routing = grouped()
    routing.add("H", 1.3, parent="G").add("H1", 1.3, parent="H")

    steps = presentation_order(routing.project, BY_BRANCH)

    groups = {routing.labels((s,))[0]: s.groups for s in steps}
    g, h = routing.ids["G"], routing.ids["H"]
    assert groups == {
        "A": (),
        "G": (),
        "G1": (g,),
        "H": (g,),
        "H1": (g, h),
        "G2": (g,),
        "Z": (),
    }


def test_by_level_presents_groups_of_a_step_after_it() -> None:
    routing = (
        Routing().add("G", 0, 0).add("L", 0, 1).add("Z", 1).add("G1", 0, 0, parent="G")
    )
    routing.link("G", "Z").link("L", "Z")

    assert routing.order(BY_LEVEL) == ["G+L", "G1", "Z"]


# Cycles


def test_cycle_raises_an_explicit_error() -> None:
    routing = Routing().add("A", 0).add("B", 1).add("C", 2).add("Free", 3)
    routing.link("A", "B", "C", "A")

    with pytest.raises(PresentationCycleError) as error:
        presentation_order(routing.project, BY_BRANCH)

    assert set(error.value.operation_ids) == {
        routing.ids["A"],
        routing.ids["B"],
        routing.ids["C"],
    }
