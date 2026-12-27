package kh.edu.istad.platform.order.restapi.controller;

import jakarta.validation.Valid;
import kh.edu.istad.platform.order.application.dto.CreateOrderResult;
import kh.edu.istad.platform.order.application.usecase.CreateOrderUseCase;
import kh.edu.istad.platform.order.application.usecase.GetCustomerOrdersUseCase;
import kh.edu.istad.platform.order.application.usecase.GetOrderByIdUseCase;
import kh.edu.istad.platform.order.application.usecase.PayOrderUseCase;
import kh.edu.istad.platform.order.restapi.dto.CreateOrderRequest;
import kh.edu.istad.platform.order.restapi.dto.InternalOrderResponse;
import kh.edu.istad.platform.order.restapi.mapper.OrderWebMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import reactor.core.publisher.Mono;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.List;
import java.util.UUID;

/** Service-to-service API for the payment service. Every call needs the shared X-Internal-Key. */
@RestController
@RequestMapping("/internal/orders")
public class InternalOrderController {
    private final GetOrderByIdUseCase getOrder;
    private final GetCustomerOrdersUseCase getCustomerOrders;
    private final PayOrderUseCase payOrder;
    private final CreateOrderUseCase createOrder;
    private final OrderWebMapper mapper;
    private final byte[] expectedKey;

    public InternalOrderController(GetOrderByIdUseCase getOrder, GetCustomerOrdersUseCase getCustomerOrders,
                                   PayOrderUseCase payOrder, CreateOrderUseCase createOrder,
                                   OrderWebMapper mapper, @Value("${order.internal-api-key:}") String key) {
        this.getOrder = getOrder;
        this.getCustomerOrders = getCustomerOrders;
        this.payOrder = payOrder;
        this.createOrder = createOrder;
        this.mapper = mapper;
        this.expectedKey = key.getBytes(StandardCharsets.UTF_8);
    }

    @GetMapping
    public Mono<List<InternalOrderResponse>> findByCustomer(
            @RequestHeader(name = "X-Internal-Key", required = false) String key,
            @RequestParam("customerId") UUID customerId) {
        authorize(key);
        return getCustomerOrders.execute(customerId).map(InternalOrderResponse::from).collectList();
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public Mono<CreateOrderResult> create(
            @RequestHeader(name = "X-Internal-Key", required = false) String key,
            @Valid @RequestBody CreateOrderRequest request) {
        authorize(key);
        return createOrder.execute(mapper.toCommand(request));
    }

    @GetMapping("/{orderId}")
    public Mono<InternalOrderResponse> findById(
            @RequestHeader(name = "X-Internal-Key", required = false) String key,
            @PathVariable("orderId") UUID orderId) {
        authorize(key);
        return getOrder.execute(orderId).map(InternalOrderResponse::from);
    }

    @PostMapping("/{orderId}/paid")
    public Mono<InternalOrderResponse> markPaid(
            @RequestHeader(name = "X-Internal-Key", required = false) String key,
            @PathVariable("orderId") UUID orderId) {
        authorize(key);
        return payOrder.execute(orderId).map(InternalOrderResponse::from);
    }

    // An unset key disables this API instead of leaving it open.
    private void authorize(String key) {
        if (expectedKey.length == 0 || key == null
                || !MessageDigest.isEqual(expectedKey, key.getBytes(StandardCharsets.UTF_8))) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "Invalid internal key");
        }
    }
}
