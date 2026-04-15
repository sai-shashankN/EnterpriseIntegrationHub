package com.hub.finance;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.hub.finance.service.SapMockService;
import com.hub.finance.service.SapMockService.FinanceValidationException;
import com.hub.finance.service.SapMockService.PurchaseOrderRequest;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class SapMockServiceTest {

    private final SapMockService sapMockService = new SapMockService();

    @Test
    void approvesPurchaseOrderWithinBudget() {
        var decision = sapMockService.validatePurchaseOrder(
            new PurchaseOrderRequest("PO-9001", "Contoso Hardware", new BigDecimal("10000.00"), "USD", "CC1100", "Jordan Patel")
        );

        assertEquals("completed", decision.status());
        assertEquals("SAP-PO-PO-9001", decision.sapDocumentNumber());
    }

    @Test
    void flagsPurchaseOrderThatExceedsBudget() {
        var decision = sapMockService.validatePurchaseOrder(
            new PurchaseOrderRequest("PO-9002", "Vendor", new BigDecimal("5000.00"), "USD", "CC1200", "Jordan Patel")
        );

        assertEquals("manual_review", decision.status());
        assertEquals(new BigDecimal("900.00"), decision.budgetSnapshot().remaining());
    }

    @Test
    void rejectsInvalidCurrency() {
        assertThrows(
            FinanceValidationException.class,
            () -> sapMockService.validatePurchaseOrder(
                new PurchaseOrderRequest("PO-9003", "Vendor", new BigDecimal("100.00"), "AUD", "CC1100", "Jordan Patel")
            )
        );
    }
}
