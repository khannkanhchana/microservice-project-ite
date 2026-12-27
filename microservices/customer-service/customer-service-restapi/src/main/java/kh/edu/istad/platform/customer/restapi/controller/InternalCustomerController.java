package kh.edu.istad.platform.customer.restapi.controller;

import jakarta.validation.Valid;
import kh.edu.istad.platform.customer.domain.usecase.GetCustomerByIdUseCase;
import kh.edu.istad.platform.customer.domain.usecase.RegisterCustomerUseCase;
import kh.edu.istad.platform.customer.restapi.dto.CustomerInitiateRequest;
import kh.edu.istad.platform.customer.restapi.dto.CustomerResponse;
import kh.edu.istad.platform.customer.restapi.mapper.CustomerWebMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import reactor.core.publisher.Mono;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.UUID;

/** Service-to-service API for the payment service. Every call needs the shared X-Internal-Key. */
@RestController
@RequestMapping("/internal/customers")
public class InternalCustomerController {
    private final GetCustomerByIdUseCase getCustomer;
    private final RegisterCustomerUseCase registerCustomer;
    private final CustomerWebMapper mapper;
    private final byte[] expectedKey;

    public InternalCustomerController(GetCustomerByIdUseCase getCustomer, RegisterCustomerUseCase registerCustomer,
                                      CustomerWebMapper mapper, @Value("${customer.internal-api-key:}") String key) {
        this.getCustomer = getCustomer;
        this.registerCustomer = registerCustomer;
        this.mapper = mapper;
        this.expectedKey = key.getBytes(StandardCharsets.UTF_8);
    }

    @GetMapping("/{userId}")
    public Mono<CustomerResponse> findById(
            @RequestHeader(name = "X-Internal-Key", required = false) String key,
            @PathVariable("userId") UUID userId) {
        authorize(key);
        return getCustomer.execute(userId).map(mapper::toResponse);
    }

    @PostMapping("/{userId}")
    public Mono<CustomerResponse> register(
            @RequestHeader(name = "X-Internal-Key", required = false) String key,
            @PathVariable("userId") UUID userId, @Valid @RequestBody CustomerInitiateRequest request) {
        authorize(key);
        return registerCustomer.execute(userId, mapper.toCommand(request)).map(mapper::toResponse);
    }

    // An unset key disables this API instead of leaving it open.
    private void authorize(String key) {
        if (expectedKey.length == 0 || key == null
                || !MessageDigest.isEqual(expectedKey, key.getBytes(StandardCharsets.UTF_8))) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid internal key");
        }
    }
}
