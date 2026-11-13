"""Bounded ANTLR unit selection, corrected from the local worker proposal."""


def collect_units(root, parser, normalize=str.upper):
    units, stack = [], [(root, "")]
    while stack:
        ctx, scope = stack.pop()
        if not hasattr(ctx, "getRuleIndex"):
            continue
        rule = parser.ruleNames[ctx.getRuleIndex()]
        if rule in {"create_package", "create_package_body"}:
            scope = normalize(ctx.package_name(0).getText())
            schema = getattr(ctx, "schema_object_name", lambda: None)()
            if schema is not None:
                scope = normalize(schema.getText()) + "." + scope
            if rule == "create_package":
                units.append((ctx, "package_spec", "plsql:" + scope))
                continue
        elif rule in {"procedure_body", "function_body"}:
            name = normalize(ctx.identifier().getText())
            scope = scope + "." + name if scope else name
            units.append(
                (ctx, "procedure" if rule == "procedure_body" else "function", "plsql:" + scope)
            )
        elif rule in {"create_procedure_body", "create_function_body"}:
            accessor = ctx.procedure_name if rule == "create_procedure_body" else ctx.function_name
            name = normalize(accessor().getText())
            scope = scope + "." + name if scope else name
            units.append(
                (
                    ctx,
                    "procedure" if rule == "create_procedure_body" else "function",
                    "plsql:" + scope,
                )
            )
        elif rule == "create_trigger":
            scope = normalize(ctx.trigger_name().getText())
            units.append((ctx, "trigger", "plsql:" + scope))
        stack.extend((child, scope) for child in reversed(getattr(ctx, "children", None) or []))
    return units
