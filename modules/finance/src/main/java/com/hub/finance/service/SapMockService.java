package com.hub.finance.service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import org.springframework.stereotype.Service;

@Service
public class SapMockService {

    private static final Set<String> ALLOWED_CURRENCIES = Set.of("USD", "EUR", "GBP", "INR");

    private final Map<String, BudgetSnapshot> budgets = Map.of(
        "CC1000", new BudgetSnapshot("CC1000", new BigDecimal("250000.00"), new BigDecimal("185500.00"), "Infrastructure Operations"),
        "CC1100", new BudgetSnapshot("CC1100", new BigDecimal("175000.00"), new BigDecimal("82000.00"), "Corporate IT"),
        "CC1200", new BudgetSnapshot("CC1200", new BigDecimal("140000.00"), new BigDecimal("139100.00"), "Facilities"),
        "CC1300", new BudgetSnapshot("CC1300", new BigDecimal("225000.00"), new BigDecimal("110000.00"), "People Operations"),
        "CC1400", new BudgetSnapshot("CC1400", new BigDecimal("300000.00"), new BigDecimal("245500.00"), "Shared Services")
    );

    private final Map<String, SapDocument> documents = Map.of(
        "4900012345", new SapDocument("4900012345", "ME23N", "Approved", LocalDate.of(2026, 3, 12), new BigDecimal("18450.75"), "USD", "CC1100", "Contoso Hardware"),
        "5100000987", new SapDocument("5100000987", "FB03", "Posted", LocalDate.of(2026, 2, 27), new BigDecimal("9800.00"), "USD", "CC1300", "Northwind Benefits"),
        "4600007721", new SapDocument("4600007721", "VA03", "Open", LocalDate.of(2026, 1, 18), new BigDecimal("42750.00"), "EUR", "CC1400", "Fabrikam Consulting"),
        "7000099123", new SapDocument("7000099123", "MIGO", "Completed", LocalDate.of(2026, 3, 30), new BigDecimal("2200.00"), "USD", "CC1000", "Wide World Importers"),
        "8800004456", new SapDocument("8800004456", "ME23N", "Manual Review", LocalDate.of(2026, 4, 2), new BigDecimal("125000.00"), "USD", "CC1200", "Graphic Design Institute")
    );

    public BudgetSnapshot getBudget(String costCenter) {
        BudgetSnapshot snapshot = budgets.get(normalize(costCenter));
        if (snapshot == null) {
            throw new FinanceValidationException("unknown_cost_center", "Unknown cost center: " + costCenter);
        }
        return snapshot;
    }

    public Optional<SapDocument> findDocument(String documentNumber) {
        return Optional.ofNullable(documents.get(documentNumber));
    }

    public PurchaseOrderDecision validatePurchaseOrder(PurchaseOrderRequest request) {
        String currency = normalizeCurrency(request.currency());
        if (!ALLOWED_CURRENCIES.contains(currency)) {
            throw new FinanceValidationException("invalid_currency", "Unsupported currency: " + request.currency());
        }
        if (request.amount().compareTo(BigDecimal.ZERO) <= 0) {
            throw new FinanceValidationException("invalid_amount", "Amount must be greater than zero.");
        }

        BudgetSnapshot budget = getBudget(request.costCenter());
        BigDecimal remainingBudget = budget.remaining();
        String sapDocumentNumber = "SAP-PO-" + request.poNumber().toUpperCase(Locale.ROOT);

        if (request.amount().compareTo(remainingBudget) <= 0) {
            return new PurchaseOrderDecision(
                "completed",
                "Purchase order validated against available budget.",
                sapDocumentNumber,
                budget,
                currency
            );
        }

        return new PurchaseOrderDecision(
            "manual_review",
            "Purchase order exceeds remaining budget for " + budget.costCenter() + ".",
            sapDocumentNumber,
            budget,
            currency
        );
    }

    private String normalize(String value) {
        return value == null ? "" : value.trim().toUpperCase(Locale.ROOT);
    }

    private String normalizeCurrency(String value) {
        return normalize(value);
    }

    public record BudgetSnapshot(
        String costCenter,
        BigDecimal budgetLimit,
        BigDecimal spent,
        String owner
    ) {
        public BigDecimal remaining() {
            return budgetLimit.subtract(spent).setScale(2, RoundingMode.HALF_UP);
        }
    }

    public record SapDocument(
        String documentNumber,
        String transactionCode,
        String status,
        LocalDate documentDate,
        BigDecimal amount,
        String currency,
        String costCenter,
        String vendorName
    ) {}

    public record PurchaseOrderRequest(
        String poNumber,
        String vendorName,
        BigDecimal amount,
        String currency,
        String costCenter,
        String requestedBy
    ) {}

    public record PurchaseOrderDecision(
        String status,
        String message,
        String sapDocumentNumber,
        BudgetSnapshot budgetSnapshot,
        String normalizedCurrency
    ) {}

    public static class FinanceValidationException extends RuntimeException {
        private final String errorCode;

        public FinanceValidationException(String errorCode, String message) {
            super(message);
            this.errorCode = errorCode;
        }

        public String getErrorCode() {
            return errorCode;
        }
    }
}
