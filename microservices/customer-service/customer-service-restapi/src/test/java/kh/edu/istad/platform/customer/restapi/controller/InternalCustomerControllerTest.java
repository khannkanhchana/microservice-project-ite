package kh.edu.istad.platform.customer.restapi.controller;

import kh.edu.istad.common.domain.valueobject.CustomerId;
import kh.edu.istad.platform.customer.domain.entity.Customer;
import kh.edu.istad.platform.customer.domain.exception.CustomerNotFoundException;
import kh.edu.istad.platform.customer.domain.usecase.GetCustomerByIdUseCase;
import kh.edu.istad.platform.customer.domain.usecase.RegisterCustomerUseCase;
import kh.edu.istad.platform.customer.domain.valueobject.Email;
import kh.edu.istad.platform.customer.domain.valueobject.PhoneNumber;
import kh.edu.istad.platform.customer.restapi.exception.RestAdvisor;
import kh.edu.istad.platform.customer.restapi.mapper.CustomerWebMapperImpl;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.reactive.server.WebTestClient;
import reactor.core.publisher.Mono;

import java.util.UUID;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

class InternalCustomerControllerTest {
    private static final String KEY = "test-internal-key";
    private final UUID id = UUID.randomUUID();
    private final GetCustomerByIdUseCase get = mock(GetCustomerByIdUseCase.class);
    private final RegisterCustomerUseCase register = mock(RegisterCustomerUseCase.class);
    private final Customer customer = Customer.Builder.builder().id(new CustomerId(id)).username("dara")
            .email(new Email("dara@example.com")).phoneNumber(new PhoneNumber("012345678")).build();

    private WebTestClient client(String configuredKey) {
        return WebTestClient.bindToController(
                        new InternalCustomerController(get, register, new CustomerWebMapperImpl(), configuredKey))
                .controllerAdvice(new RestAdvisor()).build();
    }

    @Test
    void refusesMissingWrongAndUnconfiguredKeys() {
        client(KEY).get().uri("/internal/customers/" + id).exchange().expectStatus().isUnauthorized();
        client(KEY).get().uri("/internal/customers/" + id).header("X-Internal-Key", "wrong")
                .exchange().expectStatus().isUnauthorized();
        client("").get().uri("/internal/customers/" + id).header("X-Internal-Key", "")
                .exchange().expectStatus().isUnauthorized();
        verifyNoInteractions(get);
    }

    @Test
    void returnsProfileOr404() {
        when(get.execute(id)).thenReturn(Mono.just(customer), Mono.error(new CustomerNotFoundException(id)));
        client(KEY).get().uri("/internal/customers/" + id).header("X-Internal-Key", KEY)
                .exchange().expectStatus().isOk()
                .expectBody().jsonPath("$.customerId").isEqualTo(id.toString())
                .jsonPath("$.phoneNumber").isEqualTo("012345678");
        client(KEY).get().uri("/internal/customers/" + id).header("X-Internal-Key", KEY)
                .exchange().expectStatus().isNotFound();
    }

    @Test
    void registersValidProfilesOnly() {
        when(register.execute(eq(id), any())).thenReturn(Mono.just(customer));
        client(KEY).post().uri("/internal/customers/" + id).header("X-Internal-Key", KEY)
                .header("Content-Type", "application/json").bodyValue("{}")
                .exchange().expectStatus().isBadRequest();
        verifyNoInteractions(register);
        client(KEY).post().uri("/internal/customers/" + id).header("X-Internal-Key", KEY)
                .header("Content-Type", "application/json").bodyValue("""
                        {"username":"dara","familyName":"Sok","givenName":"Dara",
                         "email":"dara@example.com","phoneNumber":"012345678"}
                        """)
                .exchange().expectStatus().isOk().expectBody().jsonPath("$.username").isEqualTo("dara");
    }
}
