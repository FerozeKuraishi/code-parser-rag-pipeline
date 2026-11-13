package demo;

class ShadowedService {
    private OwnerRepository owners;

    public Owner find(OwnerService owners) {
        return this.owners.findOwner(1);
    }

    public Object task() {
        class Nested {
            private OwnerService owners;
            public Owner nested() { return owners.findOwner(1); }
        }
        return null;
    }
}
