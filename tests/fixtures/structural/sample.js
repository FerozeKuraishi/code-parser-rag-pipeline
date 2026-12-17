export function accept(value) {
    return value.trim();
}

export class Catalog {
    refresh() { return accept("sample"); }
}
