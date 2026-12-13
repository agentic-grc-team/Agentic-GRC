"""Spanish text of the remediation templates (AGRC-275), keyed by the English text.

Covers every task, description, step and evidence item of app/services/remediation.py, including
the condition templates. tests/test_report_i18n.py fails when a template string has no entry here.
"""

REMEDIATION_ES: dict[str, str] = {
    "A recent alert with the action that was taken": "Una alerta reciente con la acción que se tomó",
    "A recent network alert review or report": "Una revisión o reporte reciente de alertas de red",
    "A recorded and validated report (for example a ticket)": (
        "Un reporte registrado y validado (por ejemplo, un ticket)"
    ),
    "Add a recovery checklist with the verification steps for restored systems, and record who "
    "confirms that normal operation has resumed.": (
        "Agregue una lista de verificación de recuperación con los pasos para comprobar los sistemas "
        "restaurados, y registre quién confirma que se reanudó la operación normal."
    ),
    "Add alerts for administrator actions and unusual sign-ins if only some are covered.": (
        "Agregue alertas para las acciones de administradores y los inicios de sesión inusuales si "
        "solo algunos están cubiertos."
    ),
    "Add an offline, immutable or offsite copy if all copies are on the main network.": (
        "Agregue una copia fuera de línea, inmutable o externa si todas las copias están en la red "
        "principal."
    ),
    "Add an owner and a last-seen date where they are missing.": (
        "Agregue un responsable y una fecha de última conexión donde falten."
    ),
    "Add it to the onboarding checklist so that new staff receive it on their first day.": (
        "Inclúyala en la lista de vinculación para que el personal nuevo la reciba el primer día."
    ),
    "Add servers, network devices and mobile devices that those tools do not show.": (
        "Agregue los servidores, dispositivos de red y dispositivos móviles que esas herramientas no "
        "muestran."
    ),
    "Add target times and the systems the current order misses.": (
        "Agregue los tiempos objetivo y los sistemas que el orden actual no incluye."
    ),
    "Add the cloud and SaaS services the current list misses, using purchasing records and the "
    "identity provider.": (
        "Agregue los servicios de nube y SaaS que faltan en la lista actual, usando los registros de "
        "compras y el proveedor de identidad."
    ),
    "Add the criteria and the decision maker to the incident response plan.": (
        "Agregue los criterios y quién toma la decisión al plan de respuesta a incidentes."
    ),
    "Add the data types or storage locations the current list misses, such as cloud services or "
    "file shares.": (
        "Agregue los tipos de datos o las ubicaciones de almacenamiento que faltan en la lista actual, "
        "como servicios en la nube o carpetas compartidas."
    ),
    "Add the events that should trigger an extra review.": (
        "Agregue los eventos que deben activar una revisión adicional."
    ),
    "Add the important systems or cloud services that are not backed up yet.": (
        "Agregue los sistemas importantes o los servicios en la nube que aún no tienen copia de respaldo."
    ),
    "Add the parties missing from the current escalation list, such as regulators or the insurer.": (
        "Agregue las partes que faltan en la lista de escalamiento actual, como los reguladores o la "
        "aseguradora."
    ),
    "Add time frames where they are missing, including legal deadlines.": (
        "Agregue los plazos donde falten, incluidos los plazos legales."
    ),
    "Add to the incident response plan the criteria that show an incident is contained, name who "
    "decides to start recovery, and record that decision for every incident.": (
        "Agregue al plan de respuesta a incidentes los criterios que indican que un incidente está "
        "contenido, defina quién decide iniciar la recuperación y registre esa decisión en cada incidente."
    ),
    "Agree on a maximum time to disable a leaver's accounts, make HR notify IT of every departure, "
    "and disable access in all systems, cloud services included, with a record of when each account "
    "was disabled.": (
        "Acuerde un tiempo máximo para desactivar las cuentas de quien se retira, haga que Recursos "
        "Humanos notifique a TI cada retiro y desactive el acceso en todos los sistemas, incluidos los "
        "servicios en la nube, dejando registro de cuándo se desactivó cada cuenta."
    ),
    "Agree on simple criteria, such as the impact of losing a system or its data, rate the "
    "inventoried assets with the business owners, and use the rating to decide protection and "
    "recovery order.": (
        "Acuerde criterios sencillos, como el impacto de perder un sistema o sus datos, califique los "
        "activos inventariados con los responsables del negocio y use la calificación para decidir la "
        "protección y el orden de recuperación."
    ),
    "Agree on the criteria and a simple scale, for example the impact on operations, customers and "
    "finances if the asset is unavailable or its data is exposed.": (
        "Acuerde los criterios y una escala sencilla, por ejemplo el impacto en la operación, los "
        "clientes y las finanzas si el activo no está disponible o sus datos quedan expuestos."
    ),
    "Agree on the maximum time between an employee's last day and disabling their accounts (for "
    "example, the same working day).": (
        "Acuerde el tiempo máximo entre el último día de un empleado y la desactivación de sus cuentas "
        "(por ejemplo, el mismo día hábil)."
    ),
    "Agree the order in which systems are recovered": "Acordar el orden en que se recuperan los sistemas",
    "Agree with the business owners the order of recovery and a target time for each.": (
        "Acuerde con los responsables del negocio el orden de recuperación y un tiempo objetivo para cada "
        "sistema."
    ),
    "Apply the checklist after every restore, in incidents and in exercises.": (
        "Aplique la lista de verificación después de cada restauración, en incidentes y en simulacros."
    ),
    "Apply the policy to every company device.": "Aplique la política a todos los dispositivos de la empresa.",
    "Approved access request or onboarding ticket for a recent hire": (
        "Solicitud de acceso aprobada o ticket de vinculación de una contratación reciente"
    ),
    "Approved information security policy with its approval date": (
        "Política de seguridad de la información aprobada, con su fecha de aprobación"
    ),
    "Asset criticality ratings or business impact analysis": (
        "Calificaciones de criticidad de activos o análisis de impacto al negocio"
    ),
    "Assign an owner to each data type.": "Asigne un responsable a cada tipo de dato.",
    "Assign an owner to each item without one.": "Asigne un responsable a cada elemento que no lo tenga.",
    "Assign an owner to each item, who is responsible for its updates and its supplier.": (
        "Asigne a cada elemento un responsable de sus actualizaciones y de su proveedor."
    ),
    "Assign an owner where one is missing.": "Asigne un responsable donde falte.",
    "Audit log settings (for example the Microsoft 365 unified audit log turned on)": (
        "Configuración de los registros de auditoría (por ejemplo, el registro de auditoría unificado de "
        "Microsoft 365 activado)"
    ),
    "Authentication methods registration report for administrators": (
        "Reporte de registro de métodos de autenticación de los administradores"
    ),
    "Automate backups and keep a separate copy": "Automatizar las copias de respaldo y mantener una copia separada",
    "Backup job configuration and schedule": "Configuración y programación de las tareas de respaldo",
    "Build and maintain a hardware inventory": "Construir y mantener un inventario de hardware",
    "Build and maintain a software and service inventory": (
        "Construir y mantener un inventario de software y servicios"
    ),
    "Check coverage regularly as devices are added.": (
        "Verifique la cobertura con regularidad a medida que se agregan dispositivos."
    ),
    "Check new accounts each month against the approved requests.": (
        "Compare cada mes las cuentas nuevas con las solicitudes aprobadas."
    ),
    "Check restored systems before returning them to use": (
        "Verificar los sistemas restaurados antes de volver a usarlos"
    ),
    "Check that the contact details are current and record each escalation.": (
        "Verifique que los datos de contacto estén vigentes y registre cada escalamiento."
    ),
    "Check the MFA registration report and confirm that every staff account is registered and "
    "covered by the policy.": (
        "Revise el reporte de registro de MFA y confirme que cada cuenta del personal está registrada y "
        "cubierta por la política."
    ),
    "Check the authentication methods report and confirm that every administrator is registered and "
    "covered by the policy.": (
        "Revise el reporte de métodos de autenticación y confirme que cada administrador está registrado "
        "y cubierto por la política."
    ),
    "Check the encryption report and fix the devices that are not encrypted.": (
        "Revise el reporte de cifrado y corrija los dispositivos que no están cifrados."
    ),
    "Check whether the existing policy is approved by management, and get that approval with a date "
    "if it is missing.": (
        "Verifique si la política existente está aprobada por la dirección y, si no lo está, obtenga esa "
        "aprobación con fecha."
    ),
    "Choose the second factor (authenticator app or hardware key) and register it for each "
    "administrator.": (
        "Elija el segundo factor (aplicación autenticadora o llave física) y regístrelo para cada "
        "administrador."
    ),
    "Choose the second factor for staff (authenticator app, or a hardware key where a phone cannot "
    "be used) and register it for each user.": (
        "Elija el segundo factor para el personal (aplicación autenticadora, o llave física donde no se "
        "pueda usar un teléfono) y regístrelo para cada usuario."
    ),
    "Classify every incident when it is recorded.": "Clasifique cada incidente al registrarlo.",
    "Classify incidents by type and severity": "Clasificar los incidentes por tipo y severidad",
    "Collect every managed device into one inventory, ideally from the device management and network "
    "tools, with an owner and a last-seen date, and keep it current.": (
        "Reúna todos los dispositivos gestionados en un solo inventario, idealmente a partir de las "
        "herramientas de gestión de dispositivos y de red, con un responsable y una fecha de última "
        "conexión, y manténgalo actualizado."
    ),
    "Communicate it to the staff who have not received it, and add it to onboarding.": (
        "Comuníquela al personal que no la ha recibido e inclúyala en la vinculación."
    ),
    "Compare the HR leavers list for the last three months with the accounts that are still active, "
    "and disable any that were missed.": (
        "Compare la lista de retiros de Recursos Humanos de los últimos tres meses con las cuentas que "
        "siguen activas, y desactive las que se pasaron por alto."
    ),
    "Compare the device inventory with the endpoint protection console to find devices without "
    "protection.": (
        "Compare el inventario de dispositivos con la consola de protección de equipos para encontrar los "
        "que no tienen protección."
    ),
    "Compare the list of administrator accounts with the accounts covered by the MFA policy, cloud "
    "services included.": (
        "Compare la lista de cuentas de administrador con las cuentas cubiertas por la política de MFA, "
        "incluidos los servicios en la nube."
    ),
    "Compare the staff accounts and the services they reach from outside the office with what the "
    "MFA policy covers today.": (
        "Compare las cuentas del personal y los servicios a los que acceden desde fuera de la oficina con "
        "lo que cubre hoy la política de MFA."
    ),
    "Conditional access policy requiring MFA for administrative roles (Entra ID)": (
        "Política de acceso condicional que exige MFA para los roles administrativos (Entra ID)"
    ),
    "Conditional access policy requiring MFA for all users": (
        "Política de acceso condicional que exige MFA para todos los usuarios"
    ),
    "Cover every device with endpoint protection and review its alerts": (
        "Proteger todos los equipos con protección de endpoints y revisar sus alertas"
    ),
    "Create accounts only from approved requests, and keep the request with the account.": (
        "Cree cuentas solo a partir de solicitudes aprobadas y conserve la solicitud junto con la cuenta."
    ),
    "Create an inventory of sensitive data": "Crear un inventario de datos sensibles",
    "Data inventory or record of processing activities": (
        "Inventario de datos o registro de actividades de tratamiento"
    ),
    "Data owner assignments": "Asignación de responsables de los datos",
    "Decide how often the policy is reviewed and what triggers an extra review, assign the owner, and "
    "keep a version history with the date and outcome of each review.": (
        "Defina cada cuánto se revisa la política y qué activa una revisión adicional, asigne el "
        "responsable y mantenga un historial de versiones con la fecha y el resultado de cada revisión."
    ),
    "Decide what must be backed up and how often, automate the backups, and keep at least one copy "
    "offline, immutable or offsite, so that the same incident cannot destroy it.": (
        "Defina qué se debe respaldar y con qué frecuencia, automatice las copias y mantenga al menos una "
        "copia fuera de línea, inmutable o externa, para que el mismo incidente no pueda destruirla."
    ),
    "Decide which systems are reviewed, how often and by whom, run the first review, remove unneeded "
    "permissions, and keep a dated record of each review and its result.": (
        "Defina qué sistemas se revisan, con qué frecuencia y quién lo hace, haga la primera revisión, "
        "retire los permisos innecesarios y conserve un registro fechado de cada revisión y su resultado."
    ),
    "Define a small set of incident categories and severity levels with their criteria, link each "
    "severity to response times, and apply them to every incident.": (
        "Defina un conjunto reducido de categorías de incidentes y niveles de severidad con sus "
        "criterios, asocie cada severidad a tiempos de respuesta y aplíquelos a cada incidente."
    ),
    "Define and enforce an offboarding procedure for accounts and access": (
        "Definir y aplicar un procedimiento de desvinculación para cuentas y accesos"
    ),
    "Define how incident reports are triaged": "Definir cómo se clasifican los reportes de incidentes",
    "Define incident escalation paths and time frames": (
        "Definir las rutas y los plazos de escalamiento de incidentes"
    ),
    "Define the account request: who may request, who approves, and how the identity is confirmed "
    "(for example against the HR record).": (
        "Defina la solicitud de cuentas: quién puede solicitar, quién aprueba y cómo se confirma la "
        "identidad (por ejemplo, contra el registro de Recursos Humanos)."
    ),
    "Define the incident categories, such as malware, account compromise, data loss and phishing.": (
        "Defina las categorías de incidentes, como malware, compromiso de cuentas, pérdida de datos y "
        "phishing."
    ),
    "Define three or four severity levels with clear criteria based on impact.": (
        "Defina tres o cuatro niveles de severidad con criterios claros basados en el impacto."
    ),
    "Define when and by whom recovery is started": "Definir cuándo y quién inicia la recuperación",
    "Define which events raise an alert, such as connections to known malicious addresses or unusual "
    "traffic volumes.": (
        "Defina qué eventos generan una alerta, como conexiones a direcciones maliciosas conocidas o "
        "volúmenes de tráfico inusuales."
    ),
    "Description or configuration of the offline, immutable or offsite copy": (
        "Descripción o configuración de la copia fuera de línea, inmutable o externa"
    ),
    "Device management report showing the encryption status of all devices": (
        "Reporte de gestión de dispositivos que muestra el estado de cifrado de todos los dispositivos"
    ),
    "Disable the leaver's accounts in every listed system and revoke active sessions and tokens.": (
        "Desactive las cuentas de quien se retira en cada sistema de la lista y revoque las sesiones y "
        "los tokens activos."
    ),
    "Document the remaining exceptions and check coverage again in the MFA registration report.": (
        "Documente las excepciones restantes y vuelva a verificar la cobertura en el reporte de registro "
        "de MFA."
    ),
    "Document the remaining exceptions and check coverage again in the authentication methods report.": (
        "Documente las excepciones restantes y vuelva a verificar la cobertura en el reporte de métodos "
        "de autenticación."
    ),
    "Enable an encryption policy in the device management tool, for example BitLocker through Intune "
    "for Windows and the built-in encryption for mobile devices.": (
        "Active una política de cifrado en la herramienta de gestión de dispositivos, por ejemplo "
        "BitLocker mediante Intune para Windows y el cifrado integrado de los dispositivos móviles."
    ),
    "Enable full-disk encryption through device management on every laptop and mobile device, store "
    "the recovery keys centrally, and check the encryption status.": (
        "Active el cifrado de disco completo mediante la gestión de dispositivos en cada portátil y "
        "dispositivo móvil, guarde las claves de recuperación de forma centralizada y verifique el "
        "estado del cifrado."
    ),
    "Encryption policy configuration (for example BitLocker through Intune)": (
        "Configuración de la política de cifrado (por ejemplo, BitLocker mediante Intune)"
    ),
    "Endpoint protection console report showing coverage of all devices": (
        "Reporte de la consola de protección de equipos que muestra la cobertura de todos los dispositivos"
    ),
    "Enforce full-disk encryption on all devices": "Exigir cifrado de disco completo en todos los dispositivos",
    "Enforce it centrally, for example with a conditional access policy that requires MFA for all "
    "administrator roles.": (
        "Hágalo obligatorio de forma centralizada, por ejemplo con una política de acceso condicional que "
        "exija MFA para todos los roles de administrador."
    ),
    "Enforce it centrally, for example with a conditional access policy that requires MFA for all "
    "users, and require MFA at the VPN or remote desktop gateway.": (
        "Hágalo obligatorio de forma centralizada, por ejemplo con una política de acceso condicional que "
        "exija MFA para todos los usuarios, y exija MFA en la VPN o en la puerta de enlace de escritorio "
        "remoto."
    ),
    "Enforce multi-factor authentication for all administrator accounts": (
        "Exigir autenticación multifactor en todas las cuentas de administrador"
    ),
    "Enforce multi-factor authentication for all staff on remote and cloud access": (
        "Exigir autenticación multifactor a todo el personal en el acceso remoto y a la nube"
    ),
    "Escalation matrix or contact list in the incident response plan": (
        "Matriz de escalamiento o lista de contactos en el plan de respuesta a incidentes"
    ),
    "Establish a periodic access review with named owners": (
        "Establecer una revisión periódica de accesos con responsables designados"
    ),
    "Every month, compare the HR leavers list with active accounts and disable any that were missed.": (
        "Cada mes, compare la lista de retiros de Recursos Humanos con las cuentas activas y desactive "
        "las que se pasaron por alto."
    ),
    "Every month, compare the HR leavers list with active accounts.": (
        "Cada mes, compare la lista de retiros de Recursos Humanos con las cuentas activas."
    ),
    "Evidence that it was communicated (intranet page, onboarding checklist)": (
        "Evidencia de que se comunicó (página de la intranet, lista de vinculación)"
    ),
    "Export the current access of each system and ask its owner to confirm or remove each permission.": (
        "Exporte los accesos actuales de cada sistema y pida a su responsable que confirme o retire cada "
        "permiso."
    ),
    "Export the devices known to the device management tool (for example Intune) and the directory.": (
        "Exporte los dispositivos que conocen la herramienta de gestión de dispositivos (por ejemplo, "
        "Intune) y el directorio."
    ),
    "Extend the encryption policy to the device types it does not cover yet, such as mobile devices.": (
        "Extienda la política de cifrado a los tipos de dispositivo que aún no cubre, como los "
        "dispositivos móviles."
    ),
    "Extend the enforcing policy to every administrator role, so MFA does not depend on each user's "
    "own setting.": (
        "Extienda la política obligatoria a todos los roles de administrador, para que el MFA no dependa "
        "de la configuración de cada usuario."
    ),
    "Extend the enforcing policy to every user and to the remaining services, so MFA does not depend "
    "on each user's own setting.": (
        "Extienda la política obligatoria a todos los usuarios y a los demás servicios, para que el MFA "
        "no dependa de la configuración de cada usuario."
    ),
    "Extend the second factor administrators already use to every staff account, through a central "
    "policy such as a conditional access policy for all users that covers email, cloud applications, "
    "VPN and remote desktop, with a short, documented list of exceptions.": (
        "Extienda el segundo factor que ya usan los administradores a todas las cuentas del personal, "
        "mediante una política central, como una política de acceso condicional para todos los usuarios "
        "que cubra el correo, las aplicaciones en la nube, la VPN y el escritorio remoto, con una lista "
        "corta y documentada de excepciones."
    ),
    "Fill in the topics the policy does not cover yet, such as incident reporting or data handling.": (
        "Complete los temas que la política aún no cubre, como el reporte de incidentes o el manejo de "
        "datos."
    ),
    "Find accounts created in the last months without an approved request, and confirm or remove "
    "them.": (
        "Identifique las cuentas creadas en los últimos meses sin una solicitud aprobada, y confírmelas "
        "o elimínelas."
    ),
    "Find the device types the current inventory misses, such as servers, network devices or mobile "
    "devices, and add them.": (
        "Identifique los tipos de dispositivo que faltan en el inventario actual, como servidores, "
        "dispositivos de red o móviles, y agréguelos."
    ),
    "Find the devices, often servers, that are not covered and add them.": (
        "Identifique los dispositivos, a menudo servidores, que no están cubiertos y agréguelos."
    ),
    "Find the important systems that the current review does not cover and assign each one an owner.": (
        "Identifique los sistemas importantes que la revisión actual no cubre y asigne un responsable a "
        "cada uno."
    ),
    "Find the network segments or devices whose traffic is not monitored and add them.": (
        "Identifique los segmentos de red o dispositivos cuyo tráfico no se monitorea y agréguelos."
    ),
    "Find the systems or account types the current procedure does not cover, such as cloud services "
    "or shared accounts, and add them to it.": (
        "Identifique los sistemas o tipos de cuenta que el procedimiento actual no cubre, como servicios "
        "en la nube o cuentas compartidas, y agréguelos."
    ),
    "Find the websites and systems that still accept unencrypted or outdated connections, require "
    "HTTPS with a current TLS version, and check them regularly.": (
        "Identifique los sitios web y sistemas que aún aceptan conexiones sin cifrar u obsoletas, exija "
        "HTTPS con una versión de TLS vigente y verifíquelos con regularidad."
    ),
    "Firewall or intrusion detection alert configuration": (
        "Configuración de alertas del firewall o del sistema de detección de intrusos"
    ),
    "Fix the ones that still accept unencrypted connections or old TLS versions.": (
        "Corrija los que aún aceptan conexiones sin cifrar o versiones antiguas de TLS."
    ),
    "For each type, record the systems and locations where it is stored, cloud services included.": (
        "Para cada tipo, registre los sistemas y ubicaciones donde se almacena, incluidos los servicios "
        "en la nube."
    ),
    "Hardware inventory export with the owner and last-seen date of each device": (
        "Exportación del inventario de hardware con el responsable y la fecha de última conexión de cada "
        "dispositivo"
    ),
    "Have senior management approve it and record the approval date.": (
        "Haga que la alta dirección la apruebe y registre la fecha de aprobación."
    ),
    "Identify every privileged account and enforce a second factor for all of them through a central "
    "policy, such as a conditional access policy scoped to administrator roles, with a short, "
    "documented list of exceptions.": (
        "Identifique todas las cuentas privilegiadas y exija un segundo factor para todas mediante una "
        "política central, como una política de acceso condicional limitada a los roles de "
        "administrador, con una lista corta y documentada de excepciones."
    ),
    "Incident classification or severity matrix": "Matriz de clasificación o de severidad de incidentes",
    "Incident record showing the decision to start recovery": (
        "Registro de incidente que muestra la decisión de iniciar la recuperación"
    ),
    "Incident records showing the category and severity": (
        "Registros de incidentes que muestran la categoría y la severidad"
    ),
    "Incident reporting and triage procedure": "Procedimiento de reporte y clasificación de incidentes",
    "Install endpoint protection on all computers and servers, check its coverage, and make sure "
    "someone reviews the alerts and records the action taken.": (
        "Instale protección de endpoints en todos los equipos y servidores, verifique su cobertura y "
        "asegúrese de que alguien revise las alertas y registre la acción tomada."
    ),
    "Install or enable protection on those devices, servers included.": (
        "Instale o active la protección en esos dispositivos, incluidos los servidores."
    ),
    "Investigate devices that are not seen for a long time and remove or retire them.": (
        "Investigue los dispositivos que llevan mucho tiempo sin conectarse y elimínelos o dé de baja."
    ),
    "Keep a dated record of each review with its owner and result, and schedule the next one.": (
        "Conserve un registro fechado de cada revisión con su responsable y resultado, y programe la "
        "siguiente."
    ),
    "Keep a dated record of each review with its owner and result.": (
        "Conserve un registro fechado de cada revisión con su responsable y resultado."
    ),
    "Keep a version history and schedule the next review.": (
        "Mantenga un historial de versiones y programe la siguiente revisión."
    ),
    "Keep at least one copy offline, immutable or offsite, with separate credentials.": (
        "Mantenga al menos una copia fuera de línea, inmutable o externa, con credenciales separadas."
    ),
    "Keep exceptions to a documented minimum, such as one monitored break-glass account with a long, "
    "securely stored password.": (
        "Reduzca las excepciones a un mínimo documentado, como una cuenta de emergencia monitoreada con "
        "una contraseña larga guardada de forma segura."
    ),
    "Keep exceptions to a documented minimum, such as service accounts that cannot use MFA, and "
    "restrict where those accounts can sign in from.": (
        "Reduzca las excepciones a un mínimo documentado, como las cuentas de servicio que no pueden usar "
        "MFA, y restrinja desde dónde pueden iniciar sesión esas cuentas."
    ),
    "Keep the contact details current in the incident response plan.": (
        "Mantenga actualizados los datos de contacto en el plan de respuesta a incidentes."
    ),
    "Keep the inventory current when software or services are bought or cancelled.": (
        "Mantenga actualizado el inventario cuando se compren o cancelen software o servicios."
    ),
    "Keep the inventory current, preferably by updating it automatically from the tools.": (
        "Mantenga actualizado el inventario, preferiblemente con actualización automática desde las "
        "herramientas."
    ),
    "Keep the logs long enough to investigate an incident.": (
        "Conserve los registros el tiempo suficiente para investigar un incidente."
    ),
    "Link each severity to a response time and the people involved.": (
        "Asocie cada severidad a un tiempo de respuesta y a las personas involucradas."
    ),
    "Link each severity to response times and the people involved.": (
        "Asocie cada severidad a tiempos de respuesta y a las personas involucradas."
    ),
    "List every account with administrator privileges in each system, including cloud services such "
    "as Microsoft 365 and emergency (break-glass) accounts.": (
        "Liste todas las cuentas con privilegios de administrador en cada sistema, incluidos los "
        "servicios en la nube como Microsoft 365 y las cuentas de emergencia (break-glass)."
    ),
    "List every system where people have accounts, including cloud services and shared or service "
    "accounts they used.": (
        "Liste todos los sistemas donde las personas tienen cuentas, incluidos los servicios en la nube y "
        "las cuentas compartidas o de servicio que usaban."
    ),
    "List of cloud and SaaS subscriptions": "Lista de suscripciones de nube y SaaS",
    "List of disabled accounts with each employee's leaving date": (
        "Lista de cuentas desactivadas con la fecha de retiro de cada empleado"
    ),
    "List of internal systems with their protocol settings": (
        "Lista de sistemas internos con su configuración de protocolos"
    ),
    "List shared or generic accounts, such as a common admin or reception login.": (
        "Liste las cuentas compartidas o genéricas, como un usuario común de administración o de recepción."
    ),
    "List the business systems and the software installed on managed devices.": (
        "Liste los sistemas del negocio y el software instalado en los dispositivos gestionados."
    ),
    "List the cloud and SaaS subscriptions, using purchasing records and the identity provider's "
    "enterprise applications.": (
        "Liste las suscripciones de nube y SaaS, usando los registros de compras y las aplicaciones "
        "empresariales del proveedor de identidad."
    ),
    "List the events that trigger an extra review: new regulations, a serious incident or a major "
    "change in technology.": (
        "Liste los eventos que activan una revisión adicional: nueva regulación, un incidente grave o un "
        "cambio tecnológico importante."
    ),
    "List the important data and systems, cloud services included, and decide how often each must be "
    "backed up.": (
        "Liste los datos y sistemas importantes, incluidos los servicios en la nube, y defina cada cuánto "
        "se debe respaldar cada uno."
    ),
    "List the important systems and, for each one, the owner who approves access.": (
        "Liste los sistemas importantes y, para cada uno, el responsable que aprueba los accesos."
    ),
    "List the public websites, web applications and internal systems that handle sensitive data.": (
        "Liste los sitios web públicos, las aplicaciones web y los sistemas internos que manejan datos "
        "sensibles."
    ),
    "List the sensitive data types the organization handles, such as customer, employee, financial "
    "and health data.": (
        "Liste los tipos de datos sensibles que maneja la organización, como datos de clientes, "
        "empleados, financieros y de salud."
    ),
    "List the sensitive data types, such as customer, employee and financial data, with the systems "
    "where they are stored and an owner for each, and keep the list current.": (
        "Liste los tipos de datos sensibles, como datos de clientes, empleados y financieros, con los "
        "sistemas donde se almacenan y un responsable para cada uno, y mantenga la lista actualizada."
    ),
    "List the services staff reach from outside the office (email, cloud applications, VPN, remote "
    "desktop) and the accounts that use them.": (
        "Liste los servicios a los que accede el personal desde fuera de la oficina (correo, aplicaciones "
        "en la nube, VPN, escritorio remoto) y las cuentas que los usan."
    ),
    "List the software, cloud and SaaS services and business systems in use, assign an owner to each, "
    "and keep the list current from purchasing and the subscriptions.": (
        "Liste el software, los servicios de nube y SaaS y los sistemas del negocio en uso, asigne un "
        "responsable a cada uno y mantenga la lista actualizada a partir de las compras y las "
        "suscripciones."
    ),
    "List the systems the business depends on, using the asset criticality ratings where they exist.": (
        "Liste los sistemas de los que depende el negocio, usando las calificaciones de criticidad de "
        "activos donde existan."
    ),
    "List who must be informed of serious incidents: management, the IT provider, the insurer, and "
    "regulators where the law requires it.": (
        "Liste a quién se debe informar de los incidentes graves: la dirección, el proveedor de TI, la "
        "aseguradora y los reguladores cuando la ley lo exija."
    ),
    "Log and review sign-ins and administrator actions": (
        "Registrar y revisar los inicios de sesión y las acciones de administradores"
    ),
    "MFA registration report for all users": "Reporte de registro de MFA de todos los usuarios",
    "Make HR notify IT of every departure on or before the last day, through a ticket or an automated "
    "feed.": (
        "Haga que Recursos Humanos notifique a TI cada retiro a más tardar el último día, mediante un "
        "ticket o una integración automática."
    ),
    "Make account creation follow an approved request with the person's identity confirmed against "
    "HR records, and replace shared or generic logins with personal accounts.": (
        "Haga que la creación de cuentas siga una solicitud aprobada con la identidad de la persona "
        "confirmada contra los registros de Recursos Humanos, y reemplace los usuarios compartidos o "
        "genéricos por cuentas personales."
    ),
    "Make encryption part of the setup of every new device.": (
        "Incluya el cifrado en la configuración de cada dispositivo nuevo."
    ),
    "Make sure every recorded incident has a category and a severity.": (
        "Asegúrese de que cada incidente registrado tenga una categoría y una severidad."
    ),
    "Make sure every report is recorded with its outcome.": (
        "Asegúrese de que cada reporte quede registrado con su resultado."
    ),
    "Make sure someone reviews the alerts and records what was done.": (
        "Asegúrese de que alguien revise las alertas y registre lo que se hizo."
    ),
    "Make sure the alerts are reviewed, not only collected.": (
        "Asegúrese de que las alertas se revisen, no solo se recolecten."
    ),
    "Make sure the ratings are used for protection and recovery decisions, and review them once a "
    "year.": (
        "Asegúrese de que las calificaciones se usen en las decisiones de protección y recuperación, y "
        "revíselas una vez al año."
    ),
    "Make sure the recovery keys are stored centrally.": (
        "Asegúrese de que las claves de recuperación se guarden de forma centralizada."
    ),
    "Make sure unneeded permissions found in a review are actually removed, not only reported.": (
        "Asegúrese de que los permisos innecesarios encontrados en una revisión se retiren de verdad, no "
        "solo se reporten."
    ),
    "Make the approved request mandatory for every new account.": (
        "Haga obligatoria la solicitud aprobada para cada cuenta nueva."
    ),
    "Monitor the backup jobs and act on failures.": (
        "Monitoree las tareas de respaldo y actúe ante las fallas."
    ),
    "Monitor the network and review its alerts": "Monitorear la red y revisar sus alertas",
    "Name an owner for the policy, for example the IT manager or a security lead.": (
        "Designe un responsable de la política, por ejemplo el jefe de TI o un líder de seguridad."
    ),
    "Name the decision maker and a deputy.": "Designe a quien toma la decisión y a un suplente.",
    "Name the owner who is responsible for keeping the policy up to date.": (
        "Designe al responsable de mantener la política actualizada."
    ),
    "Name who confirms that a restored system can be used again.": (
        "Designe quién confirma que un sistema restaurado se puede volver a usar."
    ),
    "Name who confirms the return to normal operation.": (
        "Designe quién confirma el regreso a la operación normal."
    ),
    "Name who decides to start recovery, with a deputy.": (
        "Designe quién decide iniciar la recuperación, con un suplente."
    ),
    "Name who handles the reports, including outside office hours.": (
        "Designe quién atiende los reportes, incluso fuera del horario laboral."
    ),
    "Note how each type is protected, to find data without protection.": (
        "Anote cómo se protege cada tipo, para encontrar datos sin protección."
    ),
    "Offboarding procedure": "Procedimiento de desvinculación",
    "Onboarding procedure describing how the identity is confirmed": (
        "Procedimiento de vinculación que describe cómo se confirma la identidad"
    ),
    "Policy version history with review dates": "Historial de versiones de la política con fechas de revisión",
    "Practise it in an exercise and record the result.": "Practíquelo en un simulacro y registre el resultado.",
    "Practise the decision in an incident exercise.": "Practique la decisión en un simulacro de incidente.",
    "Practise the recovery in an exercise and record the result.": (
        "Practique la recuperación en un simulacro y registre el resultado."
    ),
    "Publish it where staff can find it, such as the intranet, and announce it to everyone.": (
        "Publíquela donde el personal pueda encontrarla, como la intranet, y anúnciela a todos."
    ),
    "Rank assets by business criticality": "Clasificar los activos por criticidad para el negocio",
    "Rank the systems by business criticality, agree the recovery order and target times with the "
    "business, write them into the continuity plan, and practise them.": (
        "Clasifique los sistemas por criticidad para el negocio, acuerde con el negocio el orden de "
        "recuperación y los tiempos objetivo, escríbalos en el plan de continuidad y practíquelos."
    ),
    "Rate the assets that are not rated yet.": "Califique los activos que aún no están calificados.",
    "Rate the main systems and data with their business owners.": (
        "Califique los principales sistemas y datos con sus responsables del negocio."
    ),
    "Record an owner and the last-seen date for each device.": (
        "Registre un responsable y la fecha de última conexión de cada dispositivo."
    ),
    "Record confirming the return to normal operation after an incident or exercise": (
        "Registro que confirma el regreso a la operación normal después de un incidente o simulacro"
    ),
    "Record each alert and the action taken.": "Registre cada alerta y la acción tomada.",
    "Record each alert review and the action taken.": "Registre cada revisión de alertas y la acción tomada.",
    "Record each review and the action taken.": "Registre cada revisión y la acción tomada.",
    "Record every escalation with its time.": "Registre cada escalamiento con su hora.",
    "Record every report, the checks done and the outcome.": (
        "Registre cada reporte, las verificaciones hechas y el resultado."
    ),
    "Record of a past escalation": "Registro de un escalamiento anterior",
    "Record of a recovery exercise": "Registro de un simulacro de recuperación",
    "Record of the last access review with its date and owner": (
        "Registro de la última revisión de accesos con su fecha y responsable"
    ),
    "Record or minutes of the last review": "Registro o acta de la última revisión",
    "Record the checks and the confirmation after every restore.": (
        "Registre las verificaciones y la confirmación después de cada restauración."
    ),
    "Record the checks and the confirmation of the return to normal operation.": (
        "Registre las verificaciones y la confirmación del regreso a la operación normal."
    ),
    "Record the date and outcome of each review in a version history.": (
        "Registre la fecha y el resultado de cada revisión en un historial de versiones."
    ),
    "Record the decision and its time for every incident.": (
        "Registre la decisión y su hora en cada incidente."
    ),
    "Record the decision for every incident.": "Registre la decisión en cada incidente.",
    "Record the leaving date and the date each account was disabled.": (
        "Registre la fecha de retiro y la fecha en que se desactivó cada cuenta."
    ),
    "Record the rating in the inventory.": "Registre la calificación en el inventario.",
    "Record which items are unsupported or no longer used, and plan their removal.": (
        "Registre qué elementos ya no tienen soporte o ya no se usan, y planee su retiro."
    ),
    "Recovery checklist or runbook with the verification steps": (
        "Lista de verificación o runbook de recuperación con los pasos de comprobación"
    ),
    "Recovery priorities in the business continuity or incident response plan": (
        "Prioridades de recuperación en el plan de continuidad del negocio o de respuesta a incidentes"
    ),
    "Register a second factor for the administrators who do not have one.": (
        "Registre un segundo factor para los administradores que no lo tienen."
    ),
    "Register a second factor for the staff who do not have one.": (
        "Registre un segundo factor para el personal que no lo tiene."
    ),
    "Remove the permissions that are no longer needed and record what was removed.": (
        "Retire los permisos que ya no se necesitan y registre lo que se retiró."
    ),
    "Renew certificates automatically or track their expiry dates.": (
        "Renueve los certificados automáticamente o haga seguimiento a sus fechas de vencimiento."
    ),
    "Repeat the scan regularly and after changes.": (
        "Repita el escaneo con regularidad y después de cada cambio."
    ),
    "Replace the shared accounts that are still in use with personal ones, or assign each a named "
    "owner.": (
        "Reemplace las cuentas compartidas que aún se usan por cuentas personales, o asigne a cada una un "
        "responsable designado."
    ),
    "Replace them with personal accounts where possible, and give each remaining one a named owner and "
    "restricted use.": (
        "Reemplácelas por cuentas personales donde sea posible, y dé a cada una de las restantes un "
        "responsable designado y un uso restringido."
    ),
    "Require HTTPS, redirect plain HTTP to it, and disable old TLS versions.": (
        "Exija HTTPS, redirija el HTTP sin cifrar hacia HTTPS y desactive las versiones antiguas de TLS."
    ),
    "Require approved requests and personal accounts": (
        "Exigir solicitudes aprobadas y cuentas personales"
    ),
    "Require encrypted connections everywhere": "Exigir conexiones cifradas en todas partes",
    "Review and adjust the alert rules regularly to reduce noise.": (
        "Revise y ajuste las reglas de alerta con regularidad para reducir el ruido."
    ),
    "Review the classification after incidents and adjust the criteria.": (
        "Revise la clasificación después de los incidentes y ajuste los criterios."
    ),
    "Review the inventory when systems or processes change, at least once a year.": (
        "Revise el inventario cuando cambien los sistemas o los procesos, al menos una vez al año."
    ),
    "Review the ratings when assets change, at least once a year.": (
        "Revise las calificaciones cuando cambien los activos, al menos una vez al año."
    ),
    "Review the records regularly to improve the checks.": (
        "Revise los registros con regularidad para mejorar las verificaciones."
    ),
    "Run the first review, update the policy where needed and record the date and outcome.": (
        "Haga la primera revisión, actualice la política donde haga falta y registre la fecha y el "
        "resultado."
    ),
    "Scan the systems that were not checked yet.": "Escanee los sistemas que aún no se han verificado.",
    "Scan them to find which accept unencrypted connections or old TLS versions.": (
        "Escanéelos para encontrar cuáles aceptan conexiones sin cifrar o versiones antiguas de TLS."
    ),
    "Section of the incident response plan with the recovery criteria": (
        "Sección del plan de respuesta a incidentes con los criterios de recuperación"
    ),
    "Send the alerts to a person or a monitoring service that reviews them.": (
        "Envíe las alertas a una persona o a un servicio de monitoreo que las revise."
    ),
    "Send the alerts to someone who reviews them every working day.": (
        "Envíe las alertas a alguien que las revise cada día hábil."
    ),
    "Send the alerts to someone who reviews them.": "Envíe las alertas a alguien que las revise.",
    "Set a fixed frequency for every review, if it is not defined yet.": (
        "Fije una frecuencia para cada revisión, si aún no está definida."
    ),
    "Set a fixed review frequency if reviews only happen occasionally.": (
        "Fije una frecuencia de revisión si las revisiones solo se hacen de vez en cuando."
    ),
    "Set a review date and keep the inventory current.": (
        "Fije una fecha de revisión y mantenga el inventario actualizado."
    ),
    "Set a review schedule for the security policy": (
        "Establecer un calendario de revisión de la política de seguridad"
    ),
    "Set alerts for unusual activity, such as repeated failed sign-ins, sign-ins from unusual "
    "locations and changes to administrator roles.": (
        "Configure alertas para actividad inusual, como inicios de sesión fallidos repetidos, inicios de "
        "sesión desde ubicaciones inusuales y cambios en los roles de administrador."
    ),
    "Set or confirm the maximum time to disable a leaver's accounts, and record the disable date for "
    "every leaver.": (
        "Defina o confirme el tiempo máximo para desactivar las cuentas de quien se retira, y registre la "
        "fecha de desactivación de cada retiro."
    ),
    "Set the review frequency (for example, quarterly for privileged access and every six months for "
    "other access).": (
        "Defina la frecuencia de revisión (por ejemplo, trimestral para los accesos privilegiados y "
        "semestral para los demás)."
    ),
    "Set the review frequency, for example once a year.": (
        "Defina la frecuencia de revisión, por ejemplo una vez al año."
    ),
    "Set the time frame for each, by severity, including legal notification deadlines.": (
        "Defina el plazo para cada uno, según la severidad, incluidos los plazos legales de notificación."
    ),
    "Set up automatic backup jobs on that schedule.": (
        "Configure tareas de respaldo automáticas con esa frecuencia."
    ),
    "Set up one channel for reporting possible incidents, such as a mailbox or a ticket category, and "
    "tell staff about it.": (
        "Habilite un solo canal para reportar posibles incidentes, como un buzón de correo o una "
        "categoría de tickets, e infórmelo al personal."
    ),
    "Set up one way to report possible incidents, define the first checks that confirm whether an "
    "incident is real, and record every report and its outcome.": (
        "Habilite una sola forma de reportar posibles incidentes, defina las primeras verificaciones que "
        "confirman si un incidente es real y registre cada reporte y su resultado."
    ),
    "Sign-in alert rules or a recent log review": (
        "Reglas de alerta de inicio de sesión o una revisión reciente de registros"
    ),
    "Software and service inventory with owners": "Inventario de software y servicios con responsables",
    "Store the recovery keys centrally, not with the users.": (
        "Guarde las claves de recuperación de forma centralizada, no con los usuarios."
    ),
    "TLS configuration or scan results of public websites and applications": (
        "Configuración de TLS o resultados del escaneo de los sitios web y aplicaciones públicas"
    ),
    "Tell staff where and how to report.": "Informe al personal dónde y cómo reportar.",
    "Test a restore, so that the backups are known to work.": (
        "Pruebe una restauración, para saber que las copias de respaldo funcionan."
    ),
    "Test the escalation path in an exercise once a year.": (
        "Pruebe la ruta de escalamiento en un simulacro una vez al año."
    ),
    "Track certificate expiry and repeat the scan regularly.": (
        "Haga seguimiento al vencimiento de los certificados y repita el escaneo con regularidad."
    ),
    "Turn on alerting in the firewall or an intrusion detection system for suspicious network "
    "activity, and make sure someone reviews and acts on the alerts.": (
        "Active las alertas en el firewall o en un sistema de detección de intrusos para la actividad de "
        "red sospechosa, y asegúrese de que alguien revise las alertas y actúe."
    ),
    "Turn on audit logging in the main systems, for example the Microsoft 365 unified audit log and "
    "Active Directory auditing.": (
        "Active los registros de auditoría en los sistemas principales, por ejemplo el registro de "
        "auditoría unificado de Microsoft 365 y la auditoría de Active Directory."
    ),
    "Turn on audit logging in the main systems, such as the Microsoft 365 unified audit log and "
    "Active Directory, and set alerts for unusual sign-ins and administrator actions.": (
        "Active los registros de auditoría en los sistemas principales, como el registro de auditoría "
        "unificado de Microsoft 365 y Active Directory, y configure alertas para inicios de sesión "
        "inusuales y acciones de administradores."
    ),
    "Turn on logging and alerting on the firewall, or add an intrusion detection system.": (
        "Active los registros y las alertas en el firewall, o agregue un sistema de detección de intrusos."
    ),
    "Turn on logging in the systems where it is still off.": (
        "Active los registros en los sistemas donde aún están desactivados."
    ),
    "Update the checklist after each incident or exercise.": (
        "Actualice la lista de verificación después de cada incidente o simulacro."
    ),
    "Update the inventory automatically or on a fixed schedule.": (
        "Actualice el inventario automáticamente o con una frecuencia fija."
    ),
    "Update the inventory whenever software or services are bought or cancelled.": (
        "Actualice el inventario cada vez que se compren o cancelen software o servicios."
    ),
    "Update the order when systems or business priorities change.": (
        "Actualice el orden cuando cambien los sistemas o las prioridades del negocio."
    ),
    "Use the encryption report to find the devices that are not encrypted.": (
        "Use el reporte de cifrado para encontrar los dispositivos que no están cifrados."
    ),
    "Use the rating to decide protection measures and the order of recovery.": (
        "Use la calificación para decidir las medidas de protección y el orden de recuperación."
    ),
    "VPN or remote desktop gateway configuration showing MFA": (
        "Configuración de la VPN o de la puerta de enlace de escritorio remoto que muestra el MFA"
    ),
    "Write a recovery checklist: scan for malware, check accounts and configuration, and test the main "
    "functions and the data.": (
        "Elabore una lista de verificación de recuperación: busque malware, revise las cuentas y la "
        "configuración, y pruebe las funciones principales y los datos."
    ),
    "Write a short policy covering the main rules: accounts and passwords, devices, data handling, "
    "incident reporting and acceptable use.": (
        "Redacte una política breve con las reglas principales: cuentas y contraseñas, dispositivos, "
        "manejo de datos, reporte de incidentes y uso aceptable."
    ),
    "Write a short policy that sets the organization's security rules and who is responsible for them, "
    "have management approve it, and communicate it to every member of staff.": (
        "Redacte una política breve que establezca las reglas de seguridad de la organización y quién es "
        "responsable de ellas, haga que la dirección la apruebe y comuníquela a todo el personal."
    ),
    "Write an escalation matrix that says who is informed at each severity and within what time, with "
    "current contact details, and record every escalation.": (
        "Elabore una matriz de escalamiento que indique a quién se informa en cada severidad y en cuánto "
        "tiempo, con datos de contacto vigentes, y registre cada escalamiento."
    ),
    "Write down the criteria behind the existing ratings, if they are not documented.": (
        "Documente los criterios de las calificaciones existentes, si no están documentados."
    ),
    "Write down the criteria if severity is decided case by case.": (
        "Documente los criterios si la severidad se decide caso por caso."
    ),
    "Write down the criteria if the decision is made case by case.": (
        "Documente los criterios si la decisión se toma caso por caso."
    ),
    "Write down the first checks if they depend on each person's judgement.": (
        "Documente las primeras verificaciones si dependen del criterio de cada persona."
    ),
    "Write down the verification steps if they are done informally.": (
        "Documente los pasos de verificación si se hacen de manera informal."
    ),
    "Write the criteria that show an incident is contained, such as the cause removed, compromised "
    "accounts reset and no further malicious activity.": (
        "Escriba los criterios que indican que un incidente está contenido, como la causa eliminada, las "
        "cuentas comprometidas restablecidas y la ausencia de nueva actividad maliciosa."
    ),
    "Write the first checks that confirm whether a report is a real incident.": (
        "Escriba las primeras verificaciones que confirman si un reporte es un incidente real."
    ),
    "Write the order and the target times into the business continuity or incident response plan.": (
        "Escriba el orden y los tiempos objetivo en el plan de continuidad del negocio o de respuesta a "
        "incidentes."
    ),
    "Write the recovery order down if it is only known informally.": (
        "Documente el orden de recuperación si solo se conoce de manera informal."
    ),
    "Write, approve and communicate an information security policy": (
        "Redactar, aprobar y comunicar una política de seguridad de la información"
    ),
}

# AGRC-281: the specific risk each recommendation mitigates (the templates' issue).
REMEDIATION_ISSUES_ES = {
    'Accounts of people who have left the organization can stay active, so former employees or anyone who obtains their credentials could still sign in to company systems.': (
        'Las cuentas de personas que salieron de la organización pueden seguir activas, así que exempleados o cualquiera que obtenga sus credenciales podrían seguir iniciando sesión en los sistemas de la empresa.'
    ),
    'Administrator accounts that sign in with a password alone can be taken over with a single stolen or guessed password, which gives an attacker control over critical settings and data.': (
        'Las cuentas de administrador que inician sesión solo con contraseña pueden ser tomadas con una sola contraseña robada o adivinada, lo que da a un atacante el control de configuraciones y datos críticos.'
    ),
    'Without a regular access review, people keep permissions they no longer need, which widens the damage a compromised or misused account can do and allows privilege escalation.': (
        'Sin una revisión periódica de accesos, las personas conservan permisos que ya no necesitan, lo que amplía el daño que puede causar una cuenta comprometida o mal usada y permite la escalada de privilegios.'
    ),
    'Without an approved and communicated security policy, staff do not know what is expected of them, and security decisions depend on each person, so nobody can be held to a common standard.': (
        'Sin una política de seguridad aprobada y comunicada, el personal no sabe qué se espera de él y las decisiones de seguridad dependen de cada persona, así que no se puede exigir un estándar común.'
    ),
    'A policy that is not reviewed falls behind new threats, technology and regulations, so staff keep following rules that no longer fit and nobody is responsible for updating them.': (
        'Una política que no se revisa queda atrás frente a nuevas amenazas, tecnologías y regulaciones, así que el personal sigue reglas que ya no aplican y nadie es responsable de actualizarlas.'
    ),
    'Devices that are not in an inventory are not patched, protected or monitored, so a forgotten laptop or server can be the way an attacker gets in without anyone noticing.': (
        'Los equipos que no están en un inventario no se parchean, protegen ni monitorean, así que un portátil o servidor olvidado puede ser la puerta de entrada de un atacante sin que nadie lo note.'
    ),
    "Software, cloud and SaaS services that are not inventoried are not updated or overseen, so unsupported software or an unmanaged supplier can expose the organization's data without anyone being responsible.": (
        'El software y los servicios en la nube y SaaS que no están inventariados no se actualizan ni se supervisan, así que un software sin soporte o un proveedor no gestionado puede exponer los datos de la organización sin que nadie sea responsable.'
    ),
    'Without knowing which assets are most critical, protection and recovery effort is spread evenly, so the systems the business cannot do without may get no more attention than the rest.': (
        'Sin saber qué activos son más críticos, el esfuerzo de protección y recuperación se reparte por igual, así que los sistemas sin los que el negocio no puede funcionar pueden no recibir más atención que el resto.'
    ),
    'Without knowing what sensitive data the organization holds and where, it cannot be protected properly, and a leak may not even be recognised as one.': (
        'Sin saber qué datos sensibles tiene la organización y dónde están, no se pueden proteger adecuadamente, y una fuga puede ni siquiera reconocerse como tal.'
    ),
    'When accounts are created without an approved request and a confirmed identity, or shared accounts are used, access can be given to the wrong person and actions cannot be traced back to anyone.': (
        'Cuando las cuentas se crean sin una solicitud aprobada y una identidad confirmada, o se usan cuentas compartidas, se puede dar acceso a la persona equivocada y las acciones no se pueden atribuir a nadie.'
    ),
    'A lost or stolen laptop or phone whose disk is not encrypted exposes all the data on it, including company and customer data, to whoever has the device.': (
        'Un portátil o teléfono perdido o robado cuyo disco no está cifrado expone todos sus datos, incluidos los de la empresa y los clientes, a quien tenga el equipo.'
    ),
    'Websites and systems that accept unencrypted connections let anyone on the network read or change the data, including passwords and sensitive information.': (
        'Los sitios web y sistemas que aceptan conexiones sin cifrar permiten que cualquiera en la red lea o modifique los datos, incluidas contraseñas e información sensible.'
    ),
    "Without regular automatic backups and a copy that an attack cannot reach, ransomware or a destructive attack can make the organization's data permanently unrecoverable.": (
        'Sin copias de seguridad automáticas y periódicas y una copia que un ataque no pueda alcanzar, un ransomware o un ataque destructivo puede dejar los datos de la organización irrecuperables para siempre.'
    ),
    'Without network monitoring, an attacker moving through the network or sending data out can go unnoticed for a long time, which increases the damage.': (
        'Sin monitoreo de la red, un atacante que se mueve por la red o envía datos hacia afuera puede pasar desapercibido mucho tiempo, lo que aumenta el daño.'
    ),
    'If sign-ins and administrator actions are not logged and reviewed, a stolen account or misuse of administrator rights can go unnoticed.': (
        'Si los inicios de sesión y las acciones de los administradores no se registran y revisan, una cuenta robada o el mal uso de privilegios de administrador pueden pasar desapercibidos.'
    ),
    'Computers and servers without endpoint protection, or whose alerts nobody reviews, let malware and ransomware run without being stopped or noticed.': (
        'Los computadores y servidores sin protección de endpoint, o cuyas alertas nadie revisa, dejan que el malware y el ransomware se ejecuten sin ser detenidos ni detectados.'
    ),
    'Without a defined first check, reports of possible incidents can be ignored or handled inconsistently, so a real attack can be missed or recognised too late.': (
        'Sin una primera revisión definida, los reportes de posibles incidentes pueden ignorarse o manejarse de forma inconsistente, así que un ataque real puede pasarse por alto o reconocerse demasiado tarde.'
    ),
    'Without categories and severity levels, every incident gets the same attention, so a serious incident can wait behind minor ones.': (
        'Sin categorías y niveles de severidad, todos los incidentes reciben la misma atención, así que un incidente grave puede quedar esperando detrás de otros menores.'
    ),
    'Without defined escalation, a serious incident may not reach management, the IT provider or a regulator in time, which delays the response and can breach legal deadlines.': (
        'Sin un escalamiento definido, un incidente grave puede no llegar a tiempo a la dirección, al proveedor de TI o a un regulador, lo que retrasa la respuesta y puede incumplir plazos legales.'
    ),
    'Without criteria for moving from containment to recovery, systems can be restored while the attacker still has access, so the incident starts again.': (
        'Sin criterios para pasar de la contención a la recuperación, los sistemas pueden restaurarse mientras el atacante todavía tiene acceso, así que el incidente vuelve a empezar.'
    ),
    'Without an agreed order of recovery, systems are restored as people get to them, so the services the business depends on can stay down longer than necessary.': (
        'Sin un orden de recuperación acordado, los sistemas se restauran a medida que alguien llega a ellos, así que los servicios de los que depende el negocio pueden seguir caídos más de lo necesario.'
    ),
    'Bringing a restored system back into use without checking it can reintroduce the attacker or corrupted data, and nobody may confirm that normal operation has resumed.': (
        'Volver a poner en uso un sistema restaurado sin revisarlo puede reintroducir al atacante o datos corruptos, y puede que nadie confirme que la operación normal se reanudó.'
    ),
    'Staff accounts that sign in to email, cloud services or the internal network from outside the office with a password alone can be taken over with a single phished or reused password, which gives an attacker the mail and data that account can reach.': (
        'Las cuentas del personal que inician sesión en el correo, los servicios en la nube o la red interna desde fuera de la oficina solo con contraseña pueden ser tomadas con una sola contraseña obtenida por phishing o reutilizada, lo que da a un atacante el correo y los datos a los que esa cuenta tiene acceso.'
    ),
}

# AGRC-251: recommendations for remaining password and staff MFA gaps.
REMEDIATION_ES.update(
    {
        "Password standards": "Normas de contraseñas",
        "Weak password standards leave accounts exposed to guessed or reused passwords.": "Las normas débiles de contraseñas exponen las cuentas a contraseñas adivinadas o reutilizadas.",
        "Every account is covered by an enforced password standard.": "Todas las cuentas están cubiertas por una norma de contraseñas de cumplimiento obligatorio.",
        "Enforce password standards across all systems": "Aplique normas de contraseñas en todos los sistemas",
        "Extend the password standard to systems and accounts not fully covered today.": "Extienda la norma de contraseñas a los sistemas y cuentas que aún no están cubiertos por completo.",
        "List the password requirements enforced by each system.": "Enumere los requisitos de contraseñas que exige cada sistema.",
        "Apply the agreed minimum length and password reuse restrictions to uncovered systems.": "Aplique la longitud mínima acordada y las restricciones de reutilización de contraseñas a los sistemas sin cobertura.",
        "Test enforcement and record remaining exceptions.": "Pruebe el cumplimiento y registre las excepciones restantes.",
        "Identify systems with weaker password requirements than the agreed standard.": "Identifique los sistemas con requisitos de contraseñas más débiles que la norma acordada.",
        "Password policy settings for the affected systems": "Configuración de la política de contraseñas de los sistemas afectados",
        "Password standards and staff authentication": "Normas de contraseñas y autenticación del personal",
        "Enforce password standards and close staff MFA gaps": "Aplique normas de contraseñas y cierre las brechas de MFA del personal",
        "Weak password standards leave accounts exposed to guessed or reused passwords. Staff accounts that sign in to email, cloud services or the internal network from outside the office with a password alone can be taken over with a single phished or reused password, which gives an attacker the mail and data that account can reach.": "Las normas débiles de contraseñas exponen las cuentas a contraseñas adivinadas o reutilizadas. Las cuentas del personal que inician sesión en el correo, los servicios en la nube o la red interna desde fuera de la oficina solo con contraseña pueden ser tomadas con una sola contraseña obtenida por phishing o reutilizada, lo que da a un atacante el correo y los datos a los que esa cuenta tiene acceso.",
        "Extend the password standard to systems and accounts not fully covered today. Extend the second factor administrators already use to every staff account, through a central policy such as a conditional access policy for all users that covers email, cloud applications, VPN and remote desktop, with a short, documented list of exceptions.": "Extienda la norma de contraseñas a los sistemas y cuentas que aún no están cubiertos por completo. Extienda el segundo factor que ya usan los administradores a todas las cuentas del personal, mediante una política central, como una política de acceso condicional para todos los usuarios que cubra el correo, las aplicaciones en la nube, la VPN y el escritorio remoto, con una lista corta y documentada de excepciones.",
    }
)
