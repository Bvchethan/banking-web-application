package com.banking.app.service;

import com.banking.app.dto.AuthResponse;
import com.banking.app.dto.LoginRequest;
import com.banking.app.dto.RegisterRequest;
import com.banking.app.entity.Account;
import com.banking.app.entity.Role;
import com.banking.app.entity.RoleName;
import com.banking.app.entity.User;
import com.banking.app.exception.BadRequestException;
import com.banking.app.repository.AccountRepository;
import com.banking.app.repository.RoleRepository;
import com.banking.app.repository.UserRepository;
import com.banking.app.security.JwtService;
import jakarta.validation.Validation;
import jakarta.validation.Validator;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.math.BigDecimal;
import java.util.Set;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class AuthServiceTest {

    @Mock private UserRepository userRepository;
    @Mock private RoleRepository roleRepository;
    @Mock private AccountRepository accountRepository;
    @Mock private PasswordEncoder passwordEncoder;
    @Mock private AuthenticationManager authenticationManager;
    @Mock private JwtService jwtService;

    private AuthService authService;
    private Role customerRole;

    @BeforeEach
    void setUp() {
        authService = new AuthService(userRepository, roleRepository, accountRepository,
                passwordEncoder, authenticationManager, jwtService);
        customerRole = new Role();
        customerRole.setName(RoleName.ROLE_CUSTOMER);
    }

    @ParameterizedTest
    @CsvSource({"2,AC000000002", "3,AC000000003", "42,AC100000042"})
    void registersCustomerWithDemoBalanceAndCanLogin(long userId, String expectedAccountNumber) {
        when(userRepository.existsByEmail("new@example.com")).thenReturn(false);
        when(userRepository.existsByPhone("1234567890")).thenReturn(false);
        when(roleRepository.findByName(RoleName.ROLE_CUSTOMER)).thenReturn(Optional.of(customerRole));
        when(passwordEncoder.encode("StrongPass1!")).thenReturn("encoded-password");
        when(jwtService.generateToken(any())).thenReturn("test-token");
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User user = invocation.getArgument(0);
            user.setId(userId);
            return user;
        });

        AuthResponse registered = authService.register(validRequest());

        assertEquals("test-token", registered.getToken());
        assertEquals("new@example.com", registered.getEmail());
        ArgumentCaptor<Account> accountCaptor = ArgumentCaptor.forClass(Account.class);
        verify(accountRepository).save(accountCaptor.capture());
        assertEquals(new BigDecimal("5000.00"), accountCaptor.getValue().getBalance());
        assertEquals(expectedAccountNumber, accountCaptor.getValue().getAccountNumber());

        User savedUser = new User();
        savedUser.setId(userId);
        savedUser.setEmail("new@example.com");
        savedUser.setPassword("encoded-password");
        savedUser.setRoles(Set.of(customerRole));
        when(userRepository.findByEmail("new@example.com")).thenReturn(Optional.of(savedUser));
        LoginRequest loginRequest = new LoginRequest();
        loginRequest.setEmail("new@example.com");
        loginRequest.setPassword("StrongPass1!");
        AuthResponse loggedIn = authService.login(loginRequest);

        assertEquals("new@example.com", loggedIn.getEmail());
        assertEquals("ROLE_CUSTOMER", loggedIn.getRoles().get(0));
        verify(authenticationManager).authenticate(any(UsernamePasswordAuthenticationToken.class));
    }

    @Test
    void rejectsDuplicateEmail() {
        when(userRepository.existsByEmail("new@example.com")).thenReturn(true);
        assertEquals("Email already registered", assertThrows(BadRequestException.class,
                () -> authService.register(validRequest())).getMessage());
        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    void rejectsDuplicatePhone() {
        when(userRepository.existsByEmail("new@example.com")).thenReturn(false);
        when(userRepository.existsByPhone("1234567890")).thenReturn(true);
        assertEquals("Phone already registered", assertThrows(BadRequestException.class,
                () -> authService.register(validRequest())).getMessage());
        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    void validatesRequiredFieldsFormatsAndLengths() {
        try (var factory = Validation.buildDefaultValidatorFactory()) {
            Validator validator = factory.getValidator();
            RegisterRequest request = validRequest();
            request.setFullName(" ");
            request.setEmail("invalid-email");
            request.setPhone("12345");
            request.setPassword("short");
            request.setAddress("short");

            var violations = validator.validate(request);
            Set<String> fields = violations.stream()
                    .map(violation -> violation.getPropertyPath().toString())
                    .collect(java.util.stream.Collectors.toSet());
            assertEquals(Set.of("fullName", "email", "phone", "password", "address"), fields);
            assertTrue(violations.stream().allMatch(violation -> !violation.getMessage().isBlank()));
        }
    }

    private RegisterRequest validRequest() {
        RegisterRequest request = new RegisterRequest();
        request.setFullName("New Customer");
        request.setEmail("new@example.com");
        request.setPhone("1234567890");
        request.setPassword("StrongPass1!");
        request.setAddress("42 Banking Street");
        return request;
    }
}
