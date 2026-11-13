package demo;

public class FormattingClient {
    private OwnerFormatter formatter;

    public String formatted(String value) {
        return formatter.format(value);
    }
}
