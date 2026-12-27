package kh.edu.istad.iam.infrastructure.security;

import org.junit.jupiter.api.Test;
import org.springframework.security.core.session.SessionRegistryImpl;

import java.util.List;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class IamUserDetailsTest {
    private static IamUserDetails user(UUID uuid) {
        return new IamUserDetails(uuid, "dara", "hash", true, true, true, true, List.of());
    }

    @Test
    void sessionIsFoundForAnEqualUserOnly() {
        UUID uuid = UUID.randomUUID();
        SessionRegistryImpl sessions = new SessionRegistryImpl();
        sessions.registerNewSession("s1", user(uuid));

        assertEquals(1, sessions.getAllSessions(user(uuid), false).size());
        assertTrue(sessions.getAllSessions(user(UUID.randomUUID()), false).isEmpty());
    }
}
