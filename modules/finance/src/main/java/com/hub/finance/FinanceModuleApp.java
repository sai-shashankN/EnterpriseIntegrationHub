package com.hub.finance;

import java.util.Map;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class FinanceModuleApp {

    public static void main(String[] args) {
        SpringApplication app = new SpringApplication(FinanceModuleApp.class);
        app.setDefaultProperties(Map.of("server.port", "8002"));
        app.run(args);
    }
}
