package com.hub.finance.controller;

import com.hub.finance.service.SapMockService;
import com.hub.finance.service.SapMockService.BudgetSnapshot;
import com.hub.finance.service.SapMockService.FinanceValidationException;
import com.hub.finance.service.SapMockService.PurchaseOrderDecision;
import com.hub.finance.service.SapMockService.PurchaseOrderRequest;
import com.hub.finance.service.SapMockService.SapDocument;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping
public class CommandController {

    private final SapMockService sapMockService;

    public CommandController(SapMockService sapMockService) {
        this.sapMockService = sapMockService;
    }

    @GetMapping("/health")
    public Map<String, String> health() {
        return Map.of("status", "ok", "service", "finance-module", "version", "0.2.0");
    }

    @PostMapping("/api/v1/commands")
    public ModuleResult executeCommand(@RequestBody ModuleCommand command) {
        OffsetDateTime startedAt = OffsetDateTime.now(ZoneOffset.UTC);
        try {
            return switch (command.action()) {
                case "validate_purchase_order" -> buildResponse(command, startedAt, handlePurchaseOrderValidation(command));
                case "check_budget" -> buildResponse(command, startedAt, handleBudgetCheck(command));
                case "sap_lookup" -> buildResponse(command, startedAt, handleSapLookup(command));
                default -> buildFailure(command, startedAt, "unsupported_action", "Unsupported finance action: " + command.action());
            };
        } catch (FinanceValidationException ex) {
            return buildFailure(command, startedAt, ex.getErrorCode(), ex.getMessage());
        } catch (IllegalArgumentException ex) {
            return buildFailure(command, startedAt, "validation_error", ex.getMessage());
        }
    }

    private CommandExecution handlePurchaseOrderValidation(ModuleCommand command) {
        PurchaseOrderRequest request = new PurchaseOrderRequest(
            requiredString(command.payload(), "po_number"),
            requiredString(command.payload(), "vendor_name"),
            requiredDecimal(command.payload(), "amount"),
            requiredString(command.payload(), "currency"),
            requiredString(command.payload(), "cost_center"),
            requiredString(command.payload(), "requested_by")
        );
        PurchaseOrderDecision decision = sapMockService.validatePurchaseOrder(request);
        BudgetSnapshot budget = decision.budgetSnapshot();

        return new CommandExecution(
            decision.status(),
            List.of(Map.of("system", "sap", "reference", decision.sapDocumentNumber())),
            List.of(
                Map.of(
                    "type", "purchase_order_validation",
                    "po_number", request.poNumber(),
                    "vendor_name", request.vendorName(),
                    "amount", request.amount(),
                    "currency", decision.normalizedCurrency(),
                    "decision", decision.status(),
                    "message", decision.message()
                ),
                Map.of(
                    "type", "budget_snapshot",
                    "cost_center", budget.costCenter(),
                    "budget_limit", budget.budgetLimit(),
                    "spent", budget.spent(),
                    "remaining", budget.remaining(),
                    "owner", budget.owner()
                )
            ),
            decision.status().equals("manual_review") ? "budget_exceeded" : null,
            decision.status().equals("manual_review") ? decision.message() : null
        );
    }

    private CommandExecution handleBudgetCheck(ModuleCommand command) {
        BudgetSnapshot budget = sapMockService.getBudget(requiredString(command.payload(), "cost_center"));
        return new CommandExecution(
            "completed",
            List.of(Map.of("system", "sap_budget", "reference", budget.costCenter())),
            List.of(
                Map.of(
                    "type", "budget_snapshot",
                    "cost_center", budget.costCenter(),
                    "budget_limit", budget.budgetLimit(),
                    "spent", budget.spent(),
                    "remaining", budget.remaining(),
                    "owner", budget.owner()
                )
            ),
            null,
            null
        );
    }

    private CommandExecution handleSapLookup(ModuleCommand command) {
        String documentNumber = requiredString(command.payload(), "document_number");
        String transactionCode = requiredString(command.payload(), "transaction_code");
        SapDocument document = sapMockService.findDocument(documentNumber)
            .filter(item -> item.transactionCode().equalsIgnoreCase(transactionCode))
            .orElseThrow(() -> new FinanceValidationException("sap_document_not_found", "SAP document not found for " + documentNumber));

        return new CommandExecution(
            "completed",
            List.of(Map.of("system", "sap", "reference", document.documentNumber())),
            List.of(
                Map.of(
                    "type", "sap_document",
                    "document_number", document.documentNumber(),
                    "transaction_code", document.transactionCode(),
                    "status", document.status(),
                    "document_date", document.documentDate().toString(),
                    "amount", document.amount(),
                    "currency", document.currency(),
                    "cost_center", document.costCenter(),
                    "vendor_name", document.vendorName()
                )
            ),
            null,
            null
        );
    }

    private ModuleResult buildResponse(ModuleCommand command, OffsetDateTime startedAt, CommandExecution execution) {
        OffsetDateTime finishedAt = OffsetDateTime.now(ZoneOffset.UTC);
        long durationMs = Math.max(finishedAt.toInstant().toEpochMilli() - startedAt.toInstant().toEpochMilli(), 0L);
        return new ModuleResult(
            command.command_id(),
            execution.status(),
            startedAt,
            finishedAt,
            durationMs,
            execution.externalRefs(),
            execution.artifacts(),
            execution.errorCode(),
            execution.errorMessage()
        );
    }

    private ModuleResult buildFailure(ModuleCommand command, OffsetDateTime startedAt, String errorCode, String errorMessage) {
        OffsetDateTime finishedAt = OffsetDateTime.now(ZoneOffset.UTC);
        long durationMs = Math.max(finishedAt.toInstant().toEpochMilli() - startedAt.toInstant().toEpochMilli(), 0L);
        return new ModuleResult(
            command.command_id(),
            "failed",
            startedAt,
            finishedAt,
            durationMs,
            List.of(),
            List.of(),
            errorCode,
            errorMessage
        );
    }

    private String requiredString(Map<String, Object> payload, String key) {
        Object value = payload.get(key);
        if (!(value instanceof String stringValue) || stringValue.isBlank()) {
            throw new IllegalArgumentException("Missing required field: " + key);
        }
        return stringValue.trim();
    }

    private BigDecimal requiredDecimal(Map<String, Object> payload, String key) {
        Object value = payload.get(key);
        if (value instanceof Number number) {
            return BigDecimal.valueOf(number.doubleValue()).setScale(2, RoundingMode.HALF_UP);
        }
        if (value instanceof String stringValue && !stringValue.isBlank()) {
            return new BigDecimal(stringValue).setScale(2, RoundingMode.HALF_UP);
        }
        throw new IllegalArgumentException("Missing required numeric field: " + key);
    }

    public record ModuleCommand(
        String command_id,
        String ticket_id,
        String correlation_id,
        String module,
        String action,
        String requested_by,
        int attempt,
        boolean dry_run,
        Map<String, Object> payload
    ) {}

    public record ModuleResult(
        String command_id,
        String status,
        OffsetDateTime started_at,
        OffsetDateTime finished_at,
        long duration_ms,
        List<Map<String, Object>> external_refs,
        List<Map<String, Object>> artifacts,
        String error_code,
        String error_message
    ) {}

    private record CommandExecution(
        String status,
        List<Map<String, Object>> externalRefs,
        List<Map<String, Object>> artifacts,
        String errorCode,
        String errorMessage
    ) {}
}
