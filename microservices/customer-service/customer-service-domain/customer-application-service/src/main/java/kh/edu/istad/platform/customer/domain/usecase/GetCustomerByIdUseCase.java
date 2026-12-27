package kh.edu.istad.platform.customer.domain.usecase;

import kh.edu.istad.common.domain.valueobject.CustomerId;
import kh.edu.istad.platform.customer.domain.entity.Customer;
import kh.edu.istad.platform.customer.domain.exception.CustomerNotFoundException;
import kh.edu.istad.platform.customer.domain.port.out.CustomerRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;

import java.util.UUID;

@Component
@RequiredArgsConstructor
public class GetCustomerByIdUseCase {
    private final CustomerRepository customerRepository;

    public Mono<Customer> execute(UUID customerId) {
        return customerRepository.findById(new CustomerId(customerId))
                .switchIfEmpty(Mono.error(() -> new CustomerNotFoundException(customerId)));
    }
}
