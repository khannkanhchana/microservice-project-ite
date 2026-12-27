package kh.edu.istad.platform.order.application.usecase;

import kh.edu.istad.platform.order.application.port.out.OrderRepository;
import kh.edu.istad.platform.order.domain.entity.Order;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import reactor.core.publisher.Flux;

import java.util.UUID;

@Service
@RequiredArgsConstructor
public class GetCustomerOrdersUseCase {
    private final OrderRepository orderRepository;

    public Flux<Order> execute(UUID customerId) {
        return orderRepository.findByCustomerId(customerId);
    }
}
