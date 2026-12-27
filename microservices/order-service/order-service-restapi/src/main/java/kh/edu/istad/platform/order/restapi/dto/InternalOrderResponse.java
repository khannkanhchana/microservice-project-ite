package kh.edu.istad.platform.order.restapi.dto;

import kh.edu.istad.platform.order.domain.entity.Order;

import java.math.BigDecimal;
import java.util.List;
import java.util.UUID;

public record InternalOrderResponse(UUID orderId, UUID trackingId, UUID customerId, String status,
                                    BigDecimal totalAmount, List<Item> items) {
    public record Item(String name, int quantity, BigDecimal price, BigDecimal subTotal) {}

    public static InternalOrderResponse from(Order order) {
        return new InternalOrderResponse(order.orderId().id(), order.trackingId().id(), order.customerId().id(),
                order.status().name(), order.price().amount(),
                order.items().stream().map(item -> new Item(item.product().name(), item.quantity(),
                        item.price().amount(), item.subTotal().amount())).toList());
    }
}
