package demo;

public class OwnerService {
    private OwnerRepository owners;

    public Owner findOwner(int id) {
        return owners.findOwner(id);
    }

    public String normalizedName(String value) {
        return OwnerRules.normalize(value);
    }
}
