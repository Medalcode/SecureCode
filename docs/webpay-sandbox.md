# Webpay Plus: ambiente de integración

SecureCode puede ejecutar pagos ficticios con Webpay Plus. La integración usa exclusivamente `IntegrationType.TEST` y las credenciales públicas del SDK de Transbank. No admite credenciales productivas ni modifica suscripciones.

Para habilitar la interfaz y la API, establecer `WEBPAY_SANDBOX_ENABLED=true` en el servidor. Está deshabilitada por defecto. La URL pública usada por el navegador debe ser HTTPS, corresponder al mismo origen de la aplicación y estar autorizada en la configuración de la aplicación. En desarrollo local se puede usar localhost para pruebas en el navegador.

El propietario de la organización introduce un monto entero entre $50 y $1.000.000 CLP y es redirigido al formulario de prueba de Transbank. Los datos de tarjeta se introducen únicamente en Transbank. Al volver, el servidor confirma la transacción y consulta su estado; solo muestra aprobación cuando Transbank informa `AUTHORIZED` y código de respuesta `0`. El resultado está ligado criptográficamente al usuario, monto y orden y expira después de 15 minutos.

Este flujo de demostración no guarda un historial de pagos ni permite recuperar resultados expirados. Una respuesta no confirmada no se presenta como aprobada. Una integración comercial requeriría, entre otras cosas, persistencia y conciliación, manejo operativo de estados inciertos y la habilitación de producción de Transbank.

- [Ejemplo oficial de Webpay Plus para Python](https://proyecto-ejemplo-python.transbankdevelopers.cl/webpay-plus/)
- [Referencia oficial de estado de transacciones](https://proyecto-ejemplo-node.transbankdevelopers.cl/api-reference/webpay-plus)
- [Tarjetas de prueba de Transbank](https://www.transbankdevelopers.cl/documentacion/como_empezar#tarjetas-de-prueba)
