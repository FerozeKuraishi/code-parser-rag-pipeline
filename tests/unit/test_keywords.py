from kb.retrieve.keywords import keyword_query


def test_or_terms_split_identifiers_and_strip_syntax():
    text, symbols = keyword_query("Where does findOwnerByLastName handle HTTP 404?")
    assert "owner" in text and "last" in text and "404" in text
    assert " & " not in text and " | " in text
    assert "findownerbylastname" in symbols
    assert "where" not in text


def test_punctuation_is_data_not_query_syntax():
    text, _ = keyword_query("'; !&():* DROP TABLE --")
    assert text == "drop | table"
    assert keyword_query("the and where !!!") == ("", [])


def test_qualified_symbol_and_bounded_input():
    _, symbols = keyword_query("OwnerMapper#toOwner(OwnerFieldsDto)")
    assert "ownermapper.toowner" in symbols
    text, symbols = keyword_query(" ".join(f"Term{i}" for i in range(500)))
    assert len(text.split(" | ")) <= 64
    assert len(symbols) <= 16
