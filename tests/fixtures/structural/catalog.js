export class Catalog {
  label = "public";
  accept(value) { return value.trim(); }
  refresh(value) { return value + 1; }
}
export const clean = (value) => value.trim();
export function fetchItem(client) { return client.fetch(); }
