"""Tests for the automatic operation codes."""

import random

import pytest

from baby_plm.domain import (
    ASSEMBLY,
    LOGISTICS,
    Dependency,
    Operation,
    OperationId,
    OperationType,
    OperationTypeId,
    Position,
    Project,
    compute_codes,
)


class Routing:
    """Small builder: operations named by label, placed on a grid."""

    def __init__(self) -> None:
        self.project = Project("Frame")
        self.ids: dict[str, OperationId] = {}

    def add(
        self,
        label: str,
        row: float | None = None,
        column: float = 0.0,
        type_id: OperationTypeId | None = None,
        parent: str | None = None,
    ) -> OperationId:
        operation = Operation(label)
        if type_id is not None:
            operation = Operation(label, type_id=type_id)
        position = None if row is None else Position(column * 100, row * 100)
        self.project.add_operation(
            operation,
            position,
            parent=None if parent is None else self.ids[parent],
        )
        self.ids[label] = operation.id
        return operation.id

    def link(self, *pairs: str) -> None:
        """Add dependencies written ``"A>B"``."""
        for pair in pairs:
            upstream, downstream = pair.split(">")
            self.project.add_dependency(
                Dependency(self.ids[upstream], self.ids[downstream])
            )

    def codes(self) -> dict[str, str]:
        codes = compute_codes(self.project)
        return {label: codes[operation_id] for label, operation_id in self.ids.items()}


def documentation_example() -> Routing:
    """The routing of the "Codes automatiques" section of the architecture."""
    routing = Routing()
    routing.add("Débit", 1, 0)
    routing.add("Usinage", 0, 1)
    routing.add("Pliage", 2, 1)
    routing.add("Perçage", 1, 2)
    routing.add("Taraudage", 3, 2)
    routing.add("Ébavurage", 2, 3)
    routing.add("Soudage", 1, 4)
    routing.add("Peinture", 0, 5)
    routing.add("Marquage", 2, 5)
    routing.add("Livraison", 1, 6, type_id=LOGISTICS.id)
    routing.link(
        "Débit>Usinage",
        "Débit>Pliage",
        "Pliage>Perçage",
        "Pliage>Taraudage",
        "Perçage>Ébavurage",
        "Taraudage>Ébavurage",
        "Usinage>Soudage",
        "Ébavurage>Soudage",
        "Soudage>Peinture",
        "Soudage>Marquage",
        "Peinture>Livraison",
        "Marquage>Livraison",
    )
    return routing


def chain(labels: str) -> Routing:
    """Operations named by single letters, one per row, without dependency."""
    routing = Routing()
    for row, label in enumerate(labels):
        routing.add(label, row)
    return routing


# Trivial projects


def test_empty_project_has_no_code() -> None:
    assert compute_codes(Project("Empty")) == {}


def test_isolated_operation() -> None:
    routing = chain("A")

    assert routing.codes() == {"A": "OP1"}


def test_every_operation_gets_a_code_in_project_order() -> None:
    routing = documentation_example()

    assert list(compute_codes(routing.project)) == list(routing.project.operations)


# Numbers


def test_number_is_rank_shared_between_types() -> None:
    routing = Routing()
    routing.add("A", 0)
    routing.add("B", 1, type_id=ASSEMBLY.id)
    routing.add("C", 2, type_id=LOGISTICS.id)
    routing.link("A>B", "B>C")

    assert routing.codes() == {"A": "OP1", "B": "ASM2", "C": "LOG3"}


def test_number_is_longest_path_rank() -> None:
    routing = chain("ABCD")
    routing.link("A>B", "B>C", "A>D", "C>D")

    assert routing.codes()["D"] == "OP4"


def test_custom_type_prefix() -> None:
    routing = Routing()
    control = OperationType(OperationTypeId("control"), "Contrôle", "CTL")
    routing.project.add_operation_type(control)
    routing.add("A", 0)
    routing.add("B", 1, type_id=control.id)
    routing.link("A>B")

    assert routing.codes() == {"A": "OP1", "B": "CTL2"}


# Branch letters (S1)


def test_documentation_example() -> None:
    assert documentation_example().codes() == {
        "Débit": "OP1",
        "Usinage": "OP2A",
        "Pliage": "OP2B",
        "Perçage": "OP3BA",
        "Taraudage": "OP3BB",
        "Ébavurage": "OP4B",
        "Soudage": "OP5",
        "Peinture": "OP6A",
        "Marquage": "OP6B",
        "Livraison": "LOG7",
    }


def test_branches_follow_screen_order() -> None:
    routing = documentation_example()
    project = routing.project
    project.move_operation(routing.ids["Usinage"], Position(100, 400))

    codes = routing.codes()

    assert (codes["Pliage"], codes["Perçage"], codes["Usinage"]) == (
        "OP2A",
        "OP3AA",
        "OP2B",
    )


def test_screen_order_is_left_to_right_on_the_same_row() -> None:
    routing = Routing()
    routing.add("Right", 0, 1)
    routing.add("Left", 0, 0)

    assert routing.codes() == {"Right": "OP1B", "Left": "OP1A"}


def test_operations_without_position_come_after_in_project_order() -> None:
    routing = Routing()
    routing.add("Unplaced 1")
    routing.add("Placed", 5)
    routing.add("Unplaced 2")

    assert routing.codes() == {
        "Unplaced 1": "OP1B",
        "Placed": "OP1A",
        "Unplaced 2": "OP1C",
    }


def test_several_sources_are_branches_of_a_fork() -> None:
    routing = chain("ABJ")
    routing.link("A>J", "B>J")

    assert routing.codes() == {"A": "OP1A", "B": "OP1B", "J": "OP2"}


def test_independent_chains_are_branches() -> None:
    routing = Routing()
    routing.add("A1", 0, 0)
    routing.add("A2", 0, 1)
    routing.add("B1", 1, 0)
    routing.add("B2", 1, 1)
    routing.link("A1>A2", "B1>B2")

    assert routing.codes() == {"A1": "OP1A", "A2": "OP2A", "B1": "OP1B", "B2": "OP2B"}


def test_unclosed_branches_keep_their_letter() -> None:
    routing = chain("ABCD")
    routing.link("A>B", "A>C", "C>D")

    assert routing.codes() == {"A": "OP1", "B": "OP2A", "C": "OP2B", "D": "OP3B"}


def test_join_may_close_nested_forks_at_once() -> None:
    routing = documentation_example()
    project = routing.project
    project.remove_operation(routing.ids.pop("Ébavurage"))
    routing.link("Perçage>Soudage", "Taraudage>Soudage")

    codes = routing.codes()

    assert (codes["Perçage"], codes["Taraudage"], codes["Soudage"]) == (
        "OP3BA",
        "OP3BB",
        "OP4",
    )


def test_redundant_dependency_is_ignored() -> None:
    routing = chain("ABC")
    routing.link("A>B", "B>C", "A>C")

    assert routing.codes() == {"A": "OP1", "B": "OP2", "C": "OP3"}


def test_letters_beyond_z() -> None:
    routing = Routing()
    for index in range(27):
        routing.add(f"Op {index}", index)

    codes = routing.codes()

    assert (codes["Op 0"], codes["Op 25"], codes["Op 26"]) == ("OP1A", "OP1Z", "OP1AA")


# Fallback rule (S2)


def test_link_between_branches_falls_back_to_rank_letters() -> None:
    routing = chain("XABCDJPQ")
    routing.link("X>A", "X>B", "A>C", "B>D", "A>D", "C>J", "D>J", "J>P", "J>Q")

    assert routing.codes() == {
        "X": "OP1",
        "A": "OP2A",
        "B": "OP2B",
        "C": "OP3A",
        "D": "OP3B",
        "J": "OP4",
        "P": "OP5A",
        "Q": "OP5B",
    }


def test_fallback_only_letters_shared_ranks() -> None:
    routing = chain("XABCDEJ")
    routing.link("X>A", "X>B", "A>C", "B>D", "A>D", "C>E", "E>J", "D>J")

    assert routing.codes() == {
        "X": "OP1",
        "A": "OP2A",
        "B": "OP2B",
        "C": "OP3A",
        "D": "OP3B",
        "E": "OP4",
        "J": "OP5",
    }


def test_redundant_link_between_branches_keeps_branch_letters() -> None:
    routing = chain("XABCJ")
    routing.link("X>A", "X>B", "A>C", "B>J", "C>J", "A>B")

    # X>B is implied by X>A>B: A forks into B and C.
    assert routing.codes() == {
        "X": "OP1",
        "A": "OP2",
        "B": "OP3A",
        "C": "OP3B",
        "J": "OP4",
    }


def test_partial_join_falls_back_to_rank_letters() -> None:
    routing = chain("XYZUWE")
    routing.link("X>Y", "X>Z", "X>U", "Y>W", "Z>W", "W>E", "U>E")

    assert routing.codes() == {
        "X": "OP1",
        "Y": "OP2A",
        "Z": "OP2B",
        "U": "OP2C",
        "W": "OP3",
        "E": "OP4",
    }


def test_fallback_inside_a_branch_keeps_the_branch_letter() -> None:
    routing = chain("RUVabcdWZ")
    routing.link(
        "R>U", "R>V", "V>a", "V>b", "a>c", "b>d", "a>d", "c>W", "d>W", "U>Z", "W>Z"
    )

    assert routing.codes() == {
        "R": "OP1",
        "U": "OP2A",
        "V": "OP2B",
        "a": "OP3BA",
        "b": "OP3BB",
        "c": "OP4BA",
        "d": "OP4BB",
        "W": "OP5B",
        "Z": "OP6",
    }


# Cycles


def test_two_operation_cycle_does_not_raise() -> None:
    routing = chain("AB")
    routing.link("A>B", "B>A")

    assert routing.codes() == {"A": "OP1", "B": "OP2"}


def test_cycle_is_broken_in_screen_order() -> None:
    routing = chain("SABC")
    routing.link("S>A", "A>B", "B>C", "C>A")

    assert routing.codes() == {"S": "OP1", "A": "OP2", "B": "OP3", "C": "OP4"}


# Groups and projection


def test_children_codes_extend_group_code() -> None:
    routing = Routing()
    routing.add("X", 0)
    routing.add("G", 1, type_id=ASSEMBLY.id)
    routing.add("C1", 0, 0, parent="G")
    routing.add("C2", 0, 1, type_id=LOGISTICS.id, parent="G")
    routing.add("C3", 1, 1, parent="G")
    routing.link("X>G", "C1>C2", "C1>C3")

    assert routing.codes() == {
        "X": "OP1",
        "G": "ASM2",
        "C1": "OP2.1",
        "C2": "LOG2.2A",
        "C3": "OP2.2B",
    }


def test_nested_groups() -> None:
    routing = Routing()
    routing.add("G", 0, type_id=ASSEMBLY.id)
    routing.add("H", 0, type_id=ASSEMBLY.id, parent="G")
    routing.add("Leaf", 0, parent="H")

    assert routing.codes() == {"G": "ASM1", "H": "ASM1.1", "Leaf": "OP1.1.1"}


def test_dependency_between_levels_is_projected_on_ancestors() -> None:
    routing = Routing()
    routing.add("G1", 0, type_id=ASSEMBLY.id)
    routing.add("G2", 1, type_id=ASSEMBLY.id)
    routing.add("X", 2)
    routing.add("a", 0, parent="G1")
    routing.add("b1", 0, parent="G2")
    routing.add("b2", 1, parent="G2")
    routing.link("a>b2", "b1>b2", "b2>X")

    assert routing.codes() == {
        "G1": "ASM1",
        "G2": "ASM2",
        "X": "OP3",
        "a": "OP1.1",
        "b1": "OP2.1",
        "b2": "OP2.2",
    }


def test_dependency_with_a_group_does_not_touch_its_children_level() -> None:
    routing = Routing()
    routing.add("X", 0)
    routing.add("G", 1, type_id=ASSEMBLY.id)
    routing.add("a", 0, parent="G")
    routing.add("b", 1, parent="G")
    routing.link("X>G")

    assert routing.codes() == {
        "X": "OP1",
        "G": "ASM2",
        "a": "OP2.1A",
        "b": "OP2.1B",
    }


def test_crossed_links_between_groups_do_not_raise() -> None:
    routing = Routing()
    routing.add("A", 0, type_id=ASSEMBLY.id)
    routing.add("B", 1, type_id=ASSEMBLY.id)
    routing.add("A1", 0, parent="A")
    routing.add("A2", 1, parent="A")
    routing.add("B1", 0, parent="B")
    routing.add("B2", 1, parent="B")
    routing.link("A1>B1", "B2>A2")

    assert routing.codes() == {
        "A": "ASM1",
        "B": "ASM2",
        "A1": "OP1.1A",
        "A2": "OP1.1B",
        "B1": "OP2.1A",
        "B2": "OP2.1B",
    }


# Robustness


@pytest.mark.parametrize("seed", range(30))
def test_random_graphs_never_raise(seed: int) -> None:
    generator = random.Random(seed)
    project = Project("Random")
    ids: list[OperationId] = []
    for index in range(generator.randint(1, 15)):
        operation = Operation(f"Op {index}")
        parent = generator.choice([None, *ids]) if ids else None
        position = (
            Position(generator.random(), generator.random())
            if generator.random() < 0.7
            else None
        )
        project.add_operation(operation, position, parent=parent)
        ids.append(operation.id)
    for _ in range(generator.randint(0, 25) if len(ids) > 1 else 0):
        upstream, downstream = generator.sample(ids, 2)
        dependency = Dependency(upstream, downstream)
        if (
            dependency not in project.dependencies
            and upstream not in project.ancestors_of(downstream)
            and downstream not in project.ancestors_of(upstream)
        ):
            project.add_dependency(dependency)

    codes = compute_codes(project)

    assert set(codes) == set(ids)
    assert all(codes.values())
