package kh.edu.istad.platform.customer.domain.usecase;

import kh.edu.istad.common.domain.valueobject.CustomerId;
import kh.edu.istad.platform.customer.domain.dto.InitiateCustomerCommand;
import kh.edu.istad.platform.customer.domain.entity.Customer;
import kh.edu.istad.platform.customer.domain.port.out.CustomerEventPublisher;
import kh.edu.istad.platform.customer.domain.port.out.CustomerRepository;
import kh.edu.istad.platform.customer.domain.service.CustomerDomainServiceImpl;
import org.junit.jupiter.api.Test;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

import java.time.Duration;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

class RegisterCustomerUseCaseTest {
    private final UUID userId = UUID.randomUUID();
    private final InitiateCustomerCommand command =
            new InitiateCustomerCommand("dara", "Sok", "Dara", "dara@example.com", "012345678");
    private final CustomerRepository repository = mock(CustomerRepository.class);
    private final CustomerEventPublisher publisher = mock(CustomerEventPublisher.class);
    private final RegisterCustomerUseCase useCase =
            new RegisterCustomerUseCase(new CustomerDomainServiceImpl(), repository, publisher);

    @Test
    void usesTheLoginIdAndDoesNotWaitForKafka() {
        when(repository.findById(any())).thenReturn(Mono.empty());
        when(repository.save(any())).thenAnswer(call -> Mono.just(call.getArgument(0, Customer.class)));
        when(publisher.publish(any())).thenReturn(Mono.never());

        StepVerifier.create(useCase.execute(userId, command))
                .assertNext(saved -> assertEquals(userId, saved.getId().id()))
                .expectComplete().verify(Duration.ofSeconds(5));
        verify(publisher, timeout(2000)).publish(any());
    }

    @Test
    void returnsAnExistingProfileUnchanged() {
        Customer existing = Customer.Builder.builder().id(new CustomerId(userId)).username("first").build();
        when(repository.findById(any())).thenReturn(Mono.just(existing));

        StepVerifier.create(useCase.execute(userId, command)).expectNext(existing).verifyComplete();
        verify(repository, never()).save(any());
    }

    @Test
    void returnsTheWinnerWhenTwoRequestsInsertAtOnce() {
        Customer winner = Customer.Builder.builder().id(new CustomerId(userId)).username("first").build();
        when(repository.findById(any())).thenReturn(Mono.empty(), Mono.just(winner));
        when(repository.save(any())).thenReturn(Mono.error(new IllegalStateException("duplicate key")));

        StepVerifier.create(useCase.execute(userId, command)).expectNext(winner).verifyComplete();
        verifyNoInteractions(publisher);
    }
}
