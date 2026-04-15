package com.hub.finance;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest
@AutoConfigureMockMvc
class CommandControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @Test
    void validatesPurchaseOrderWithinBudget() throws Exception {
        mockMvc.perform(post("/api/v1/commands")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "command_id": "cmd-fin-001",
                      "ticket_id": "ticket-fin-001",
                      "correlation_id": "corr-fin-001",
                      "module": "finance",
                      "action": "validate_purchase_order",
                      "requested_by": "workflow-engine",
                      "attempt": 1,
                      "dry_run": false,
                      "payload": {
                        "po_number": "PO-1001",
                        "vendor_name": "Contoso Hardware",
                        "amount": 18000.50,
                        "currency": "USD",
                        "cost_center": "CC1100",
                        "requested_by": "Jordan Patel"
                      }
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("completed"))
            .andExpect(jsonPath("$.external_refs[0].reference").value("SAP-PO-PO-1001"))
            .andExpect(jsonPath("$.artifacts[1].remaining").value(93000.0));
    }

    @Test
    void routesPurchaseOrderToManualReviewWhenOverBudget() throws Exception {
        mockMvc.perform(post("/api/v1/commands")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "command_id": "cmd-fin-002",
                      "ticket_id": "ticket-fin-002",
                      "correlation_id": "corr-fin-002",
                      "module": "finance",
                      "action": "validate_purchase_order",
                      "requested_by": "workflow-engine",
                      "attempt": 1,
                      "dry_run": false,
                      "payload": {
                        "po_number": "PO-1002",
                        "vendor_name": "Graphic Design Institute",
                        "amount": 5000.00,
                        "currency": "USD",
                        "cost_center": "CC1200",
                        "requested_by": "Jordan Patel"
                      }
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("manual_review"))
            .andExpect(jsonPath("$.error_code").value("budget_exceeded"));
    }

    @Test
    void returnsBudgetSnapshot() throws Exception {
        mockMvc.perform(post("/api/v1/commands")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "command_id": "cmd-fin-003",
                      "ticket_id": "ticket-fin-003",
                      "correlation_id": "corr-fin-003",
                      "module": "finance",
                      "action": "check_budget",
                      "requested_by": "workflow-engine",
                      "attempt": 1,
                      "dry_run": false,
                      "payload": {
                        "cost_center": "CC1000"
                      }
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("completed"))
            .andExpect(jsonPath("$.artifacts[0].cost_center").value("CC1000"));
    }

    @Test
    void returnsSapDocumentDetails() throws Exception {
        mockMvc.perform(post("/api/v1/commands")
                .contentType(MediaType.APPLICATION_JSON)
                .content("""
                    {
                      "command_id": "cmd-fin-004",
                      "ticket_id": "ticket-fin-004",
                      "correlation_id": "corr-fin-004",
                      "module": "finance",
                      "action": "sap_lookup",
                      "requested_by": "workflow-engine",
                      "attempt": 1,
                      "dry_run": false,
                      "payload": {
                        "transaction_code": "ME23N",
                        "document_number": "4900012345"
                      }
                    }
                    """))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.status").value("completed"))
            .andExpect(jsonPath("$.artifacts[0].vendor_name").value("Contoso Hardware"));
    }
}
