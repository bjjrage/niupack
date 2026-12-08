# NIUPACK · Horas extra

Addon para Odoo 17. El piloto usa las vistas nativas de Empleados, el portal de Odoo y cuentas ficticias. [Demo y comparación de pantallas](evidence/index.html).

## Demo con una tablet y dos empleados

1. Ingresá como Producción. En **Empleados → Horas extra → Autorizar en lote**, Troquelado aparece preseleccionada si es tu única sección. Marcá las casillas de José y Ana, revisá la fecha y la ventana prevista y pulsá **Guardar**. Hasta ese momento la tablet permanece vacía.
2. En otra sesión, ingresá como Tablet. Desde **Mi cuenta → Tablet de sección** tocá **José Demo · Entrada**. Abrí el QR con la cámara del celular o un lector externo.
3. Ingresá con la cuenta de José y tocá **Confirmar entrada**. El celular y la tablet muestran el comprobante que devolvió Odoo.
4. Abrí **Mi cuenta → Mis horas extra**. La entrada sigue visible al reabrir el navegador. En la misma fila de la tablet, Entrada queda bloqueada y Salida se habilita. Tocá Salida y confirmala desde el celular. La fila sigue visible durante el día, con ambos botones bloqueados.
5. Marcá la entrada de Ana y dejá la salida pendiente. En **Mis horas extra**, abrí la fila de Ana para solicitar una corrección. El historial muestra diez marcaciones por página. Entrá como RR. HH. en **Correcciones**, resolvela y revisá el registro original y el historial desde Administración.
6. En **Horas extra → Registros**, RR. HH. elige **Día** y filtra por sección y empleado. Marca **Aprobar** y pulsa **Guardar**. Una aprobación guardada bloquea la casilla. Para revocarla pulsa el estado verde **Aprobada** de ese empleado: la operación se guarda directamente, actualiza el importe y libera la casilla para volver a aprobar. La revocación no guarda ni descarta aprobaciones pendientes de otros empleados. **Descartar** cancela únicamente las casillas pendientes, identificadas como **Por aprobar**. El historial conserva quién aprobó o revocó y cuándo; sin confirmación del servidor la aprobación sigue vigente.

**Mes** es de consulta: una fila por funcionario con sección, horas registradas, aprobadas, pendientes e importe acumulado. La sección se obtiene de las marcaciones del período: si el funcionario trabajó en varias, se muestran sus nombres en la misma fila. Mantiene los filtros de sección y empleado y exporta ese resumen, incluida la sección, a CSV. No muestra marcaciones individuales, casillas, Guardar ni botones de revocación. Las sesiones sin salida se señalan sin inventar duración.

El lanzador local abre cada perfil ficticio con un clic. Los perfiles de demo se cargan con su identidad y permisos de Odoo.

## Instalación en pruebas

Usá Odoo 17, PostgreSQL y las dependencias de la distribución de Odoo. El addon depende de `hr` y `portal` y utiliza `qrcode` y una versión de `pytz` con datos de Paraguay actualizados (2025.2 o posterior). En Enterprise agregá el directorio autorizado de addons Enterprise y conservá los addons estándar en `--addons-path`.

```sh
./odoo-bin -c /ruta/odoo-dev.conf -d niupack_overtime_qa \
  --addons-path=addons,/ruta/a/enterprise,/ruta/a/niupack/odoo_addons \
  -i niupack_overtime --test-tags /niupack_overtime --stop-after-init
./odoo-bin -c /ruta/odoo-dev.conf -d niupack_overtime_qa \
  --addons-path=addons,/ruta/a/enterprise,/ruta/a/niupack/odoo_addons
```

La configuración debe apuntar a la base PostgreSQL de desarrollo. Habilitá los datos de demostración solo en la base ficticia. Para una base de pruebas existente con identidades reales usá `--without-demo=all`. Para escanear desde dispositivos diferentes abrí Odoo en la tablet con una URL HTTPS de pruebas alcanzable desde el celular. El QR toma el origen de esa página, incluido el protocolo y el host que reconoce Odoo detrás del proxy.

El portal **Mis horas extra** conserva el encabezado y navegación de Odoo. Los filtros, indicadores y filas compactas usan estilos limitados a `.o_niupack_overtime`; el detalle y la solicitud de corrección se despliegan por fila. [Antes y después en escritorio y celular](evidence/portal-ui-comparacion.html).

## Pruebas reproducibles

`tests/browser_portal_ui.py` verifica el portal actual en Firefox a 1440, 390 y 320 píxeles: alineación y ancho de los desplegables, Escape, detalle con teclado, filtros mes/año, estado vacío, enlace de corrección y conservación de los registros.

Para verificar Mes con varios días: ejecutar `tests/seed_month_review.py` mediante Odoo shell exclusivamente en `niupack_overtime_audit`, después del piloto QR; luego `tests/browser_month_summary.py`. Compara tabla y CSV contra sumas independientes de PostgreSQL, excluye el mes anterior, prueba filtros y verifica que aprobar/revocar un día actualice Mes sin cambiar las otras fechas. Evidencia: `evidence/rrhh-mes-pruebas.json`.

La auditoría completa está en `tests/browser_flow_audit.py`. Ejecutala con Firefox instalado, una base ficticia vacía y su `tests/demo_menu.py` activo. Parámetros `--menu`, `--database` y `--evidence`. Recorre Producción, QR de José y Ana, confirmaciones y aprobación/revocación diaria en RR. HH.. Comprueba las casillas, Guardar, Descartar, revocación desde el estado, bloqueo, reaprobación, aislamiento y filtros contra PostgreSQL. La regresión de RRHH también se ejecuta por separado con `tests/browser_status_flow.py`; las solicitudes verificadas quedan en `evidence/rrhh-estado-regresion.json`.

Instalá `playwright` y `zxing-cpp` en el entorno de QA. Usá `playwright install chromium` o pasá un Chromium ya instalado con `--browser`. Ejecutá el piloto en una base ficticia recién instalada. El script lee el PNG que generó Odoo, decodifica el QR y abre la URL en otro contexto de navegador. Configurá una vez `NIUPACK_DEMO_ODOO_SHELL` como lista JSON con el comando de shell de la base ficticia. Debe usar los mismos addons y el mismo directorio de datos que el Odoo local.

```sh
export NIUPACK_DEMO_ODOO_SHELL='["./odoo-bin","shell","-c","/ruta/odoo-dev.conf","-d","niupack_overtime_qa","--no-http"]'
python odoo_addons/niupack_overtime/tests/browser_pilot.py --url http://127.0.0.1:8069
export OVERTIME_BROWSER_FIXTURE=/tmp/niupack-overtime-browser.json
./odoo-bin shell -c /ruta/odoo-dev.conf -d niupack_overtime_qa \
  --addons-path=addons,/ruta/a/enterprise,/ruta/a/niupack/odoo_addons \
  < odoo_addons/niupack_overtime/tests/browser_fixture.py
python odoo_addons/niupack_overtime/tests/browser_pilot.py --url http://127.0.0.1:8069 \
  --fixtures "$OVERTIME_BROWSER_FIXTURE"
```

`--evidence <directorio>` guarda capturas. `--reference` captura lista y formulario de Empleados, y el portal en la tablet ficticia de Odoo local. Ese modo usa el perfil de RR. HH. ficticio.

## Resultado de la prueba local

Odoo 17 Community desde el código oficial (`d245fcda`), PostgreSQL 16.15 y Chromium. Pasaron cinco pruebas de Odoo y los recorridos de navegador del piloto y las excepciones.

- José completó entrada y salida con dos QR. Una visita sin sesión recibió la redirección de Odoo y pudo continuar al QR con la sesión de demo. Dos POST concurrentes devolvieron el mismo comprobante y el portal recuperó la sesión al reabrir. Revocar y volver a autorizar exige un QR nuevo.
- El navegador rechazó la cuenta incorrecta, la tablet como empleado, un QR vencido, una salida sin entrada y una sección ajena. Sin conexión no hubo comprobante ni marca.
- Ana dejó una salida pendiente, solicitó una corrección y vio su aprobación. Administración consultó el mismo registro, con historial y marcas originales. RR. HH. cerró un mes histórico y descargó el CSV.
- Se decodificó el PNG real del QR en Chromium con tamaños de celular y tablet. Queda pendiente el recorrido con los dispositivos físicos de NIUPACK y su panel móvil Enterprise.

## Permisos

| Perfil | Acceso |
| --- | --- |
| Empleado | Portal o usuario interno ya vinculado mediante `hr.employee.user_id`. Consulta sus propias marcaciones y solicita correcciones. |
| Producción | Autoriza en lote y puede revocar antes de la entrada en secciones que le fueron asignadas. |
| Tablet | Cuenta portal con rol **Tablet**. Solo consulta autorizaciones y genera códigos en sus secciones asignadas. |
| Administración | Consulta registros, correcciones y cierres de las empresas activas. Exporta los meses aprobados. |
| RR. HH. | Incluye Administración. Configura secciones, resuelve correcciones con motivo y aprueba meses vencidos. |

RR. HH. configura las secciones en **Empleados → Horas extra → Secciones** mediante departamentos existentes. Los operarios conservan su cuenta y se vinculan desde **Empleados → Ajustes de RR. HH. → Usuario relacionado**. Para probar el aislamiento asigná cada cuenta a su rol operativo. Los permisos de Administración y RR. HH. amplían el ámbito a la empresa.

El QR caduca a los 90 segundos. Odoo guarda su huella y valida la cuenta, empresa, autorización, sección, acción y vencimiento. Abrir el enlace solo prepara la confirmación. El envío con CSRF registra hora del servidor y consume el código en una transacción. La tablet muestra el resultado consultando al servidor. El QR reduce la marcación por terceros y la presencia física queda sin verificar.

## Criterios aplicados

- La ventana prevista orienta a Producción y admite cruce de medianoche. La entrada se habilita en la fecha autorizada de Asunción. Una salida pendiente sigue disponible al día siguiente. Los sellos y duraciones se conservan con precisión de segundos.
- **Registrado** usa exclusivamente marcas originales. **Revisado** usa las horas vigentes tras una corrección. **Aprobado** se genera en el cierre mensual. Cada sesión se atribuye al mes de la fecha autorizada de entrada. La duración incluye todo el intervalo, también si cruza de mes.
- Los pendientes de salida y las solicitudes abiertas bloquean la aprobación del mes. Una autorización sin entrada puede quedar sin usar. Para una salida faltante, el registro original sigue sin salida incluso después de una corrección aprobada.
- La aprobación cierra el mes a nuevas marcas y correcciones. El CSV contiene una fila por empleado con tiempo registrado y aprobado, tanto en horas, minutos y segundos como en segundos enteros.

## Integración con NIUPACK

En Ajustes → Acerca de, el entorno remoto indicó **Odoo 17.0+e (Edición Enterprise)**. En la inspección de solo lectura se identificaron el módulo `hr`, la ficha de `hr.employee`, el campo **Usuario relacionado** y el backend web nativo. El menú de la cuenta consultada mostraba Empleados. El menú del addon cuelga de `hr.menu_hr_root`, con listas, formularios y filtros nativos. Si staging confirma otra ubicación, un addon de integración puede mover `niupack_overtime.menu_overtime` bajo el menú de Asistencias indicado por NIUPACK.

El enlace de operario está aislado en la extensión QWeb `niupack_overtime.portal_link` de `portal.portal_my_home`. El destino estable es `/my/overtime`. Si NIUPACK tiene otro panel, integrá ese enlace en su menú existente y reutilizá su layout desde la extensión de vistas. La tablet entra desde el portal nativo o por `/niupack/overtime/tablet`. La ruta de confirmación conserva la sesión de Odoo y usa su login. La apariencia y navegación del panel móvil real quedan por comprobar con un perfil de operario y el entorno Enterprise de pruebas.

Confirmá hosting y versión desde el proyecto Odoo.sh o con el responsable de infraestructura. Odoo.sh y un servidor propio admiten addons Python. Odoo Online no admite un addon Python de este tipo. El entorno vinculado se consultó en solo lectura y el código permanece en la rama local. [Hosting de Odoo 17](https://www.odoo.com/documentation/17.0/administration/hosting.html)

### Pago mensual de prueba

Los salarios ficticios tienen vigencia por empleado. José tiene Gs. 4.000.000 mensuales y Ana Gs. 3.200.000. La demo divide el salario mensual por 200 horas y multiplica por 1,5. Solo valoriza segundos aprobados, usando la vigencia del día trabajado. Redondea a guaraníes al totalizar cada empleado por mes. El detalle diario muestra importes aproximados al guaraní. La fórmula, los recargos y el origen salarial real quedan sujetos a validación de Administración. No se envían importes a nómina.
