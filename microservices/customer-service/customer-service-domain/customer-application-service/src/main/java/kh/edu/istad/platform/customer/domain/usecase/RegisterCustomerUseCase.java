package kh.edu.istad.platform.customer.domain.usecase;

import kh.edu.istad.common.domain.valueobject.CustomerId;
import kh.edu.istad.platform.customer.domain.dto.InitiateCustomerCommand;
import kh.edu.istad.platform.customer.domain.entity.Customer;
import kh.edu.istad.platform.customer.domain.event.CustomerInitiatedEvent;
import kh.edu.istad.platform.customer.domain.port.out.CustomerEventPublisher;
import kh.edu.istad.platform.customer.domain.port.out.CustomerRepository;
import kh.edu.istad.platform.customer.domain.service.CustomerDomainService;
import kh.edu.istad.platform.customer.domain.valueobject.Email;
import kh.edu.istad.platform.customer.domain.valueobject.PhoneNumber;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;

import java.util.UUID;

/** Creates the profile of a logged-in user. An existing profile is returned unchanged. */
@Slf4j
@Component
@RequiredArgsConstructor
public class RegisterCustomerUseCase {
    private final CustomerDomainService customerDomainService;
    private final CustomerRepository customerRepository;
    private final CustomerEventPublisher customerEventPublisher;

    public Mono<Customer> execute(UUID userId, InitiateCustomerCommand command) {
        CustomerId id = new CustomerId(userId);
        return customerRepository.findById(id)
                .switchIfEmpty(Mono.defer(() -> create(id, command)));
    }

    private Mono<Customer> create(CustomerId id, InitiateCustomerCommand command) {
        Customer customer = Customer.Builder.builder()
                .username(command.username())
                .familyName(command.familyName())
                .givenName(command.givenName())
                .email(new Email(command.email()))
                .phoneNumber(new PhoneNumber(command.phoneNumber()))
                .build();
        CustomerInitiatedEvent event = customerDomainService.registerCustomer(customer, id);
        return customerRepository.save(customer)
                .doOnNext(saved -> publish(event))
                // Two requests at once: the second insert fails, so return the profile the first one saved.
                .onErrorResume(error -> customerRepository.findById(id).switchIfEmpty(Mono.error(error)));
    }

    /** Checkout must not wait for Kafka, which blocks for a minute when it is down. */
    private void publish(CustomerInitiatedEvent event) {
        Mono.defer(() -> customerEventPublisher.publish(event))
                .subscribeOn(Schedulers.boundedElastic())
                .subscribe(ignored -> { }, error -> log.error("Customer {} saved, but its event was not sent",
                        event.getCustomer().getId().id(), error));
    }
}
