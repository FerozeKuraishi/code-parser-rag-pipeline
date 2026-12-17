from kb.scope_match import glossary_terms, key_in_scope


def test_key_in_scope_across_java_python_kotlin_typescript_and_js():
    assert key_in_scope(
        "java:com.acme.orders.OrderService#create()", {"packages": ["com.acme.orders"]}
    )
    assert not key_in_scope(
        "java:com.acme.orders_extra.OrderService", {"packages": ["com.acme.orders"]}
    )

    assert key_in_scope("py:orders.service.OrderService.create", {"packages": ["orders.service"]})
    assert not key_in_scope("py:orders_extra.run", {"packages": ["orders"]})

    assert key_in_scope(
        "ts:src/app/orders/order.service.ts#OrderService.get", {"packages": ["src/app/orders"]}
    )
    assert not key_in_scope(
        "ts:src/app/orders_extra/order.service.ts#OrderService.get",
        {"packages": ["src/app/orders"]},
    )

    assert key_in_scope(
        "kt:src/main/kotlin/com/acme/orders/Order.kt#Order", {"packages": ["com.acme.orders"]}
    )
    assert not key_in_scope(
        "kt:src/main/kotlin/com/acme/orders_extra/Order.kt#Order", {"packages": ["com.acme.orders"]}
    )

    assert key_in_scope("js:src/orders/client.js#fetchOrder", {"packages": ["src/orders"]})
    assert not key_in_scope(
        "js:src/orders_extra/client.js#fetchOrder", {"packages": ["src/orders"]}
    )


def test_key_in_scope_tables_and_passthrough_types():
    assert key_in_scope("table:PUBLIC.OWNERS", {"schemas": ["public"]})
    assert not key_in_scope("table:BILLING.INVOICES", {"schemas": ["public"]})
    assert key_in_scope("table:BILLING.INVOICES", {"schemas": []})
    assert key_in_scope("api:GET /orders", {"packages": ["orders"], "schemas": ["public"]})


def test_glossary_terms_extracts_tables_and_classes_across_languages():
    keys = [
        "table:PUBLIC.ORDER_ITEMS",
        "java:com.acme.PetOwner",
        "java:com.acme.PetOwner#getName()",
        "py:pkg.models.InvoiceRecord",
        "py:pkg.models.compute_tax",
        "kt:src/Order.kt#ShippingAddress",
        "kt:src/Order.kt#ShippingAddress.validate()",
        "kt:src/Order.kt#TopLevelFn(String)",
        "ts:src/owner.ts#OwnerProfile",
        "ts:src/owner.ts#OwnerProfile.load",
    ]
    assert glossary_terms(keys) == {
        "order items": "table:PUBLIC.ORDER_ITEMS",
        "pet owner": "java:com.acme.PetOwner",
        "invoice record": "py:pkg.models.InvoiceRecord",
        "shipping address": "kt:src/Order.kt#ShippingAddress",
        "owner profile": "ts:src/owner.ts#OwnerProfile",
    }
