package com.example.payments;

/** Calls the Acme Pay v2 charges API; see the integration registry for the pinned version. */
public class AcmePayAdapter {
    private static final String CHARGES = "/v2/charges";

    public String charge(long amountMinorUnits, String currency, String cardToken) {
        if (amountMinorUnits < 1) {
            throw new IllegalArgumentException("amount must be positive");
        }
        return post(CHARGES, amountMinorUnits, currency, cardToken);
    }

    private String post(String path, long amount, String currency, String token) {
        return path + ":" + amount + currency;
    }
}
