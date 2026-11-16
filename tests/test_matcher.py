"""Ambiguity and word-boundary tests for the skills matcher (roadmap Phase 1)."""

import pytest

from tailor.taxonomy import Taxonomy


@pytest.fixture(scope="module")
def taxonomy():
    return Taxonomy.load()


def ids(taxonomy: Taxonomy, text: str) -> set[str]:
    return {hit.skill.id for hit in taxonomy.find(text)}


def test_go_to_market_is_not_the_go_language(taxonomy):
    assert "go" not in ids(taxonomy, "We need a Go to market strategy.")


def test_golang_is_the_go_language(taxonomy):
    assert "go" in ids(taxonomy, "Backend services are written in Go.")


def test_rd_is_not_the_r_language(taxonomy):
    assert "r" not in ids(taxonomy, "Our R&D team ships weekly.")


def test_r_language_is_r(taxonomy):
    assert "r" in ids(taxonomy, "Analyse the data in R.")


def test_cpp_is_not_c(taxonomy):
    found = ids(taxonomy, "Experience with C++ templates.")
    assert "cpp" in found
    assert "c" not in found


def test_csharp_is_not_c(taxonomy):
    found = ids(taxonomy, "We build APIs in C#.")
    assert "csharp" in found
    assert "c" not in found


def test_standalone_c_is_c(taxonomy):
    assert "c" in ids(taxonomy, "Firmware written in C for microcontrollers.")


def test_dotnet_node_and_cicd(taxonomy):
    found = ids(taxonomy, "Deploy .NET services on Node.js with CI/CD.")
    assert {"dotnet", "nodejs", "ci-cd"} <= found


def test_aliases_and_word_boundaries(taxonomy):
    assert "react" in ids(taxonomy, "Built with React.js and ReactJS.")
    assert "sql" not in ids(taxonomy, "We use NoSQL document stores.")
    assert "java" not in ids(taxonomy, "We write JavaScript and TypeScript.")


def test_deny_phrases_are_scoped_to_the_whole_sentence(taxonomy):
    assert "go" not in ids(taxonomy, "Go to market quickly with our platform.")
    assert "go" in ids(taxonomy, "Go and Kubernetes experience required.")


def test_every_dictionary_entry_compiles_and_finds_its_own_name(taxonomy):
    for skill in taxonomy.skills:
        assert skill.pattern.search(skill.name), f"{skill.id} does not match its own name"
