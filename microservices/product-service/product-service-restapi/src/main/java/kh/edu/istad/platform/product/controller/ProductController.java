package kh.edu.istad.platform.product.controller;


import kh.edu.istad.platform.product.application.usecase.GetAllProductsUseCase;
import kh.edu.istad.platform.product.client.ProductGrpcClient;
import kh.edu.istad.platform.product.dto.CreateProductDto;
import kh.edu.istad.platform.product.dto.ProductResponseDto;
import build.buf.gen.product.ProductResponse;
import lombok.RequiredArgsConstructor;

import java.util.List;

import io.grpc.StatusRuntimeException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/products")
@RequiredArgsConstructor
public class ProductController {

    private final ProductGrpcClient productGrpcClient;
    private final GetAllProductsUseCase getAllProductsUseCase;

    @GetMapping
    public List<ProductResponseDto> getAllProducts() {
        return getAllProductsUseCase.execute().stream()
                .map(product -> new ProductResponseDto(product.id(), product.name(), product.price(), product.quantity()))
                .toList();
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    public ProductResponseDto createProduct(@RequestBody CreateProductDto createProductDto){
        ProductResponse grpcResponse = productGrpcClient.createProduct(
                createProductDto.name(),
                createProductDto.price(),
                createProductDto.quantity()
        );

        return ProductResponseDto.fromGrpcResponse(grpcResponse);
    }

    @ExceptionHandler(StatusRuntimeException.class)
    public ProblemDetail handleGrpcError(StatusRuntimeException exception) {
        return switch (exception.getStatus().getCode()) {
            case NOT_FOUND -> ProblemDetail.forStatusAndDetail(HttpStatus.NOT_FOUND, "Product not found");
            case INVALID_ARGUMENT -> ProblemDetail.forStatusAndDetail(HttpStatus.BAD_REQUEST, "Invalid product request");
            default -> ProblemDetail.forStatusAndDetail(HttpStatus.SERVICE_UNAVAILABLE, "Product service unavailable");
        };
    }

    @GetMapping("/{id}")
    public ProductResponseDto getProductById(@PathVariable("id") String id) {
        ProductResponse grpcResponse = productGrpcClient.getProductById(id);
        return ProductResponseDto.fromGrpcResponse(grpcResponse);
    }

}
