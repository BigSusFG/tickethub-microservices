# Arquitectura y patrones

## Flujo de compra

```text
Frontend -> Gateway -> Reservation Service -> Seat Service -> PostgreSQL row lock
                    -> Saga Service
                       1. Order Service
                       2. Payment Service
                       3. Reservation confirm / Seat confirm
                       4. Ticket Service
                       5. Order complete
```

## Saga

Si `payments` falla despues de crear la orden:

```text
Order PENDING -> Payment FAIL -> Order CANCELLED -> Reservation CANCELLED -> Seats AVAILABLE
```

Si un paso posterior al pago falla:

```text
Payment PAID -> downstream FAIL -> Refund -> Revoke tickets -> Release seats -> Cancel order
```

## Outbox + RabbitMQ

`orders` cambia el estado y escribe el evento en `outbox` dentro de la misma transaccion PostgreSQL. Un worker publica pendientes en RabbitMQ. Si RabbitMQ se cae, el evento permanece sin publicar y se reintenta despues.

## Degradacion

- recommendations DOWN: se oculta `Tambien podria interesarte`.
- payments DOWN: el checkout se deshabilita, pero conciertos/asientos siguen disponibles.
- tickets DOWN: `Mis boletos` desaparece del menu.
- monitor muestra UP/DOWN de cada servicio.

## Circuit Breaker

El Gateway cuenta fallos de `recommendations`. Despues de 3 errores abre el circuito por 20 segundos y deja de enviar llamadas al servicio caido.

## Service discovery

Docker Compose resuelve los nombres internos (`concerts`, `seats`, `payments`, etc.). No se usa Consul/Eureka en local.

## Arquitectura en vivo

`monitor-service` expone `/topology`, que combina metadata de la arquitectura con health checks reales. El frontend representa esa informacion con SVG y refresca cada 3 segundos.

Los estados son dinamicos. Las relaciones se declaran una sola vez porque este proyecto no incorpora un service mesh. Una topologia descubierta completamente a partir del trafico requeriria una herramienta adicional de observabilidad distribuida, lo cual se evita deliberadamente para mantener la practica sencilla.

## Pruebas de evidencia

- `test_full_flow.py`: valida la transaccion completa y su cancelacion.
- `test_concurrency.py`: cinco solicitudes simultaneas sobre el mismo asiento.
- `test_saga_failure.py`: falla de pago y compensacion.
- `test_degradation.py`: detiene/reinicia recomendaciones y pagos mediante Docker Compose.
- `run_evidence_suite.py`: ejecuta las pruebas y genera un TXT reutilizable en el reporte.
