# TicketHub - Practica de Microservicios

Simulacion academica de una plataforma de venta de boletos tipo Ticketmaster.

## Stack

- React + Vite (PWA)
- FastAPI (todos los microservicios)
- PostgreSQL
- RabbitMQ
- Docker + Docker Compose

## Microservicios

- `gateway`: punto de entrada y circuit breaker de recomendaciones.
- `concerts`: catalogo de conciertos.
- `seats`: mapa y estado de asientos; usa bloqueo transaccional.
- `reservations`: reserva temporal de asientos.
- `orders`: ordenes + Transactional Outbox.
- `payments`: pago simulado y reembolsos.
- `tickets`: emision y cancelacion de boletos.
- `users`: perfil simple.
- `recommendations`: sugerencias de otros conciertos.
- `saga`: orquesta compra y compensaciones.
- `monitor`: health checks de servicios e infraestructura.
- `notifications`: consumidor de eventos RabbitMQ.

## Arquitectura local

```text
React PWA -> Nginx -> API Gateway
                    |-> concerts
                    |-> seats
                    |-> reservations
                    |-> saga -> orders -> PostgreSQL
                    |        -> payments
                    |        -> tickets
                    |-> users
                    |-> recommendations
                    |-> monitor

orders -> Outbox -> RabbitMQ -> notifications
```

Docker Compose proporciona descubrimiento por nombre (`http://seats:8000`, etc.).

## Requisitos

Solo necesitas instalar:

1. Docker Desktop
2. Git (para subirlo despues a GitHub)

No necesitas instalar PostgreSQL, RabbitMQ, Node ni Python en Windows para ejecutar la aplicacion completa.

## 1. Ejecutar todo localmente

Copia .env.example a .env y define dos contrasenas aleatorias distintas en formato hexadecimal para POSTGRES_PASSWORD y RABBITMQ_PASSWORD. No subas .env a Git. El proyecto Compose se llama tickethub-cloud y tiene volumenes independientes de main. Deten el proyecto original antes de iniciar esta rama para evitar conflictos de puertos.

Abre PowerShell o CMD dentro de esta carpeta:

```powershell
docker compose up --build
```

La primera compilacion descarga imagenes y dependencias.

Cuando termine, abre:

- Aplicacion: http://localhost:3000
- Gateway Swagger: http://localhost:8000/docs
- Monitor: http://localhost:8010/status
- RabbitMQ Management: http://localhost:15672
  - usuario y password: RABBITMQ_USER y RABBITMQ_PASSWORD de .env

Servicios individuales (Swagger):

- concerts: http://localhost:8101/docs
- seats: http://localhost:8102/docs
- reservations: http://localhost:8103/docs
- orders: http://localhost:8104/docs
- payments: http://localhost:8105/docs
- tickets: http://localhost:8106/docs
- users: http://localhost:8107/docs
- recommendations: http://localhost:8108/docs
- saga: http://localhost:8109/docs
- notifications: http://localhost:8110/docs

## 2. Flujo normal para probar

1. Abre `http://localhost:3000`.
2. Guarda nombre y correo.
3. Abre un concierto.
4. Selecciona `Seleccionar asientos`.
5. Elige uno o varios asientos verdes.
6. Presiona `Reservar 2 min`.
7. En Checkout deja desmarcado `Simular fallo de pago`.
8. Presiona `Confirmar compra`.
9. Abre `Mis boletos`.
10. Puedes cancelar la compra y los asientos vuelven a quedar disponibles.

## 3. Prueba de concurrencia

Instala `requests` en tu Python local si hace falta:

```powershell
python -m pip install requests
```

Ejecuta:

```powershell
python scripts/test_concurrency.py
```

Cinco clientes intentan reservar `A1` al mismo tiempo. Solo uno debe recibir exito; los demas reciben `409 Conflict`.

## 4. Probar degradacion: apagar recomendaciones

Con la app abierta en el detalle de un concierto:

```powershell
docker compose stop recommendations
```

Espera unos segundos. En `Estado` aparecera `recommendations DOWN` y la seccion `Tambien podria interesarte` desaparece.

Para recuperarlo:

```powershell
docker compose start recommendations
```

El Gateway tambien implementa circuit breaker: despues de varios fallos deja de llamar temporalmente a recomendaciones.

## 5. Probar degradacion: apagar pagos

```powershell
docker compose stop payments
```

La navegacion, conciertos y asientos siguen funcionando, pero en Checkout desaparece la posibilidad de confirmar y se muestra que pagos no esta disponible.

Recuperar:

```powershell
docker compose start payments
```

## 6. Probar Saga y compensacion

No apagues nada. Haz una reserva y en Checkout activa:

`Simular fallo de pago para probar Saga`

La secuencia esperada es:

```text
Reservation OK
Order OK
Payment FAILED
Compensation OK
Order CANCELLED
Seats RELEASED
```

El asiento vuelve a `AVAILABLE`.

Tambien puedes apagar `payments` justo antes de confirmar para simular una falla real de servicio.

## 7. Probar Outbox y broker

RabbitMQ esta en:

http://localhost:15672

Credenciales: RABBITMQ_USER y RABBITMQ_PASSWORD de .env.

Al completar o cancelar una orden, `orders` escribe primero un evento en la tabla `outbox` dentro de PostgreSQL. Un worker intenta publicarlo a RabbitMQ. Si RabbitMQ esta detenido, el evento queda pendiente.

Prueba:

```powershell
docker compose stop rabbitmq
```

Completa/cancela operaciones. Luego:

```powershell
docker compose start rabbitmq
```

El publisher vuelve a intentar y entrega los eventos pendientes a `notifications`.

## 8. Ver monitor

Desde navegador:

http://localhost:8010/status

O:

```powershell
python scripts/show_status.py
```

## 9. Reiniciar toda la practica desde cero

Esto borra tambien la base de datos local:

```powershell
docker compose down -v
docker compose up --build
```

## 10. Detener todo sin borrar datos

```powershell
docker compose down
```

## 11. Subir a GitHub

Crea un repositorio vacio en GitHub, por ejemplo `tickethub-microservices`.

Dentro de esta carpeta ejecuta:

```powershell
git init
git add .
git commit -m "Practica microservicios TicketHub"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/tickethub-microservices.git
git push -u origin main
```

El repositorio ya incluye `.gitignore` y no contiene contrasenas reales.

## 12. Preparado para nube

### VM Ubuntu con Docker (AWS EC2, Azure VM, Google Compute Engine)

Clona cloud-ready, configura .env e instala Git, Docker Engine y Compose. Ejecuta docker compose up -d --build. Los puertos publicados solo escuchan en loopback; PostgreSQL y AMQP quedan en la red Docker. No abras los puertos de aplicacion en el firewall. Accede desde tu PC mediante:

```bash
ssh -L 3000:127.0.0.1:3000 -L 8000:127.0.0.1:8000 -L 8010:127.0.0.1:8010 -L 8103:127.0.0.1:8103 -L 15672:127.0.0.1:15672 usuario@IP_VM
```

Abre http://localhost:3000. Para acceso publico usa un proxy HTTPS autenticado hacia el frontend en un origen independiente. No expongas API ni interfaces administrativas sin proteccion. Las pruebas de degradacion deben ejecutarse en la VM, pues controlan Docker localmente. Los volumenes de PostgreSQL y RabbitMQ conservan datos; cambiar .env no cambia las credenciales de volumenes ya inicializados. No uses down -v salvo que quieras eliminar datos.

### Alternativa avanzada: servicios administrados


Cada componente ya tiene Dockerfile y toda configuracion entre servicios usa variables de entorno. Por eso el mismo codigo puede desplegarse despues en Azure, AWS o Google Cloud reemplazando:

- Docker Compose -> servicio de contenedores de la nube.
- PostgreSQL local -> PostgreSQL administrado.
- RabbitMQ local -> RabbitMQ/servicio de mensajeria administrado.
- URLs internas -> variables de entorno de la nube.

No hace falta reescribir la logica de negocio.

## Correccion PostgreSQL 18

El proyecto usa `postgres:18-alpine`. Desde PostgreSQL 18 la imagen oficial monta los datos persistentes en `/var/lib/postgresql`, no en `/var/lib/postgresql/data`. Si se intento ejecutar una version anterior de este proyecto, reinicia los volumenes locales antes del primer arranque corregido:

```powershell
docker compose down -v
docker compose up --build
```

`down -v` elimina solamente los volumenes declarados por este proyecto. Usalo aqui porque todavia no existen datos que necesites conservar.


## Correccion V3 - Reservaciones

Se corrigio la persistencia de `seat_codes` en PostgreSQL JSONB usando el adaptador `Jsonb` de Psycopg 3.
La interfaz ahora muestra `Reservando...` y cualquier error de reserva directamente junto al boton.

Para actualizar una instalacion V2 conservando la base de datos:

```powershell
docker compose up -d --build reservations gateway frontend
```

## V4 - Pruebas automaticas y arquitectura en vivo

Esta version agrega evidencia automatizada sobre el flujo completo y un mapa visual de los microservicios.

### Mapa de arquitectura

Abre la aplicacion y entra a `Arquitectura`.

El frontend consulta cada 3 segundos:

- `GET /api/system/status`
- `GET /api/system/topology`

El `monitor-service` ejecuta health checks y devuelve nodos, conexiones y estado. React dibuja el mapa mediante SVG. Los nodos UP aparecen verdes y los DOWN rojos. Las conexiones del sistema se declaran como metadata en el monitor; los estados se obtienen automaticamente de los health checks.

Esto evita agregar Grafana, Jaeger, Kiali o un service mesh solo para la practica.

### Prueba automatica completa

Con Docker Compose ejecutandose, haz doble clic en:

```text
PRUEBAS_EVIDENCIA.bat
```

Ejecuta automaticamente:

1. Flujo end-to-end: usuario -> concierto -> asientos -> reserva -> Saga -> pago -> tickets -> Outbox/RabbitMQ -> cancelacion.
2. Concurrencia: cinco clientes compiten por el mismo asiento; se espera 1 HTTP 201 y 4 HTTP 409.
3. Saga fallida: se rechaza el pago intencionalmente y se verifica la compensacion.

Al finalizar guarda un archivo de texto en:

```text
evidencias/suite_evidencia_FECHA_HORA.txt
```

Ese archivo puede utilizarse como evidencia en el reporte.

### Suite completa incluyendo caida de servicios

Ejecuta:

```text
PRUEBAS_EVIDENCIA_COMPLETA.bat
```

Ademas de las pruebas anteriores, Docker detiene y recupera automaticamente:

- `recommendations`
- `payments`

La prueba confirma que el monitor detecta DOWN/UP y que el resto del sistema sigue respondiendo.

### Ver la actividad entre microservicios en consola

Ejecuta:

```text
VER_LOGS.bat
```

Se muestran en vivo los logs de:

- gateway
- reservations
- seats
- saga
- orders
- payments
- tickets
- notifications
- monitor

Despues, en otra consola ejecuta `PRUEBAS_EVIDENCIA.bat`. Esto permite capturar simultaneamente la evidencia de los tests y las llamadas reales entre servicios.

### Pruebas individuales

```powershell
python -m pip install -r scripts/requirements.txt
python scripts/test_full_flow.py
python scripts/test_concurrency.py
python scripts/test_saga_failure.py
python scripts/test_degradation.py
```

La prueba de concurrencia ya no usa A1 de manera fija: busca automaticamente un asiento AVAILABLE y libera la reserva ganadora al terminar para no ensuciar los datos.
