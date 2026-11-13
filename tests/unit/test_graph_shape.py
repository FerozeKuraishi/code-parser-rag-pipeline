import pytest

from kb.retrieve.graph import api_shape


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("api:GET /owners/{ownerId}", "api:GET /owners/{id}"),
        ("api:GET /pettypes/{petTypeId}", "api:GET /pettypes/{typeId}"),
        ("api:POST /owners/{ownerId}/pets", "api:POST /owners/{x}/pets"),
        ("api:GET /a/{id:\\d+}", "api:GET /a/{other}"),
    ],
)
def test_route_templates_that_differ_only_in_names_share_a_shape(first, second):
    assert api_shape(first) == api_shape(second) is not None


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("api:GET /owners/{ownerId}", "api:DELETE /owners/{ownerId}"),
        ("api:GET /owners/{ownerId}", "api:GET /owners/{ownerId}/pets"),
        ("api:GET /owners/{ownerId}", "api:GET /owners"),
        ("api:GET /owners/{ownerId}", "api:GET /pets/{ownerId}"),
        ("api:GET /owners/{ownerId}", "api:GET /owners/{ownerId}/"),
        ("api:GET /owners/{a}{b}", "api:GET /owners/{a}"),
    ],
)
def test_different_methods_segments_or_literals_never_match(first, second):
    assert api_shape(first) != api_shape(second)


def test_non_api_keys_have_no_shape():
    assert api_shape("java:demo.Owner#get({id})") is None
    assert api_shape("table:PUBLIC.OWNERS") is None
