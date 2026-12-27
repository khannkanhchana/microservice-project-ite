package kh.edu.istad.platform.order.application.usecase;

import kh.edu.istad.platform.order.application.port.out.OrderRepository;
import kh.edu.istad.platform.order.domain.entity.Order;
import kh.edu.istad.platform.order.domain.exception.DomainException;
import kh.edu.istad.platform.order.domain.valueobject.OrderStatus;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import reactor.core.publisher.Mono;

import java.util.UUID;

/** Marks an order as paid. Repeated confirmations are accepted, because the payment service retries. */
@Service
@RequiredArgsConstructor
public class PayOrderUseCase {
    private final OrderRepository orderRepository;

    public Mono<Order> execute(UUID orderId) {
        return orderRepository.findById(orderId)
                .switchIfEmpty(Mono.error(() -> new DomainException("Order not found: " + orderId)))
                .flatMap(order -> order.status() == OrderStatus.PAID || order.status() == OrderStatus.APPROVED
                        ? Mono.just(order)
                        : Mono.defer(() -> orderRepository.save(order.pay())));
    }
}
