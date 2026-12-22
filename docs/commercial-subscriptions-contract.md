# Contrato: suscripciones comerciales

## Alcance acordado

Un administrador de plataforma puede registrar expresamente una suscripción comercial de un propietario existente, con el plan, el monto acordado en CLP y la fecha prevista del próximo cobro. El registro no ejecuta cobros ni emite facturas. La pantalla financiera distingue las suscripciones comerciales de los planes y pruebas no facturables, y presenta el importe previsto como pendiente, nunca como ingreso confirmado.

## Reglas de aceptación

- Los planes existentes y las pruebas conservan su clasificación; no se convierten automáticamente en comerciales.
- No se infiere un precio contractual del catálogo de demostración. El administrador debe introducir el monto y la fecha acordados.
- El período debe estar vigente al registrarse, usando la fecha UTC; el cargo previsto puede ser futuro. No se programa la activación anticipada ni se renueva automáticamente.
- Un registro comercial debe referirse a un propietario existente y a un plan válido; requiere validación en el servidor y controles de concurrencia para evitar duplicados.
- Solo `platform_admin` puede registrar, consultar o exportar los datos comerciales. Los cambios quedan en la auditoría administrativa.
- Los importes pendientes, vencidos y cancelados no se presentan como pagos recibidos. El ingreso confirmado, los costos y la utilidad permanecen como no disponibles sin fuentes verificables.
- La interfaz explica que el registro no crea facturas ni cobra automáticamente; filtros y exportación mantienen las mismas distinciones.
- Se prueban permisos, validaciones, duplicados, datos existentes, filtros, exportación y uso en pantallas pequeñas. La migración debe verificarse en una base aislada antes de considerar su aplicación productiva.
