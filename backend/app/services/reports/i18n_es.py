"""Spanish catalog of the report's fixed text (AGRC-275), keyed by the English text.

Neutral Latin American Spanish, in the formal register of an audit report for a Colombian client.
Placeholders in braces must match the English key (tests/test_report_i18n.py checks this).
Remediation steps use the formal imperative (usted), as Aligo's own recommendations do.
"""

from app.services.reports.i18n_es_remediation import REMEDIATION_ES, REMEDIATION_ISSUES_ES

ES: dict[str, str] = {
    # --- PDF: titles, sections and table headers -------------------------------------------
    "#": "#",
    "(evidence pending)": "(evidencia pendiente)",
    "(partially assessed)": "(evaluada parcialmente)",
    "1. Organization and assessment": "1. Organización y evaluación",
    "2. Scope": "2. Alcance",
    "3. Summary": "3. Resumen",
    "4. Reviewed results": "4. Resultados revisados",
    "5. Pending review": "5. Pendientes de revisión",
    "6. Exclusions (not applicable)": "6. Exclusiones (no aplica)",
    "7. Microsoft 365 configuration evidence": "7. Evidencia de configuración de Microsoft 365",
    "8. Maturity (provisional)": "8. Madurez (provisional)",
    "9. Gaps, risks and remediation": "9. Brechas, riesgos y remediación",
    "; default target": "; objetivo por defecto",
    "; needs review": "; requiere revisión",
    "<b>Digitally signed by Agentic GRC</b>": "<b>Firmado digitalmente por Agentic GRC</b>",
    "<b>Evidence</b>": "<b>Evidencia</b>",
    "<b>Posture by CSF function</b> (provisional, not a NIST rating)": (
        "<b>Postura por función del CSF</b> (provisional, no es una calificación del NIST)"
    ),
    "<b>Remediation roadmap</b>": "<b>Hoja de ruta de remediación</b>",
    "Action": "Acción",
    "Agentic GRC — Confidential": "Agentic GRC — Confidencial",
    "Any modification made after signing invalidates this signature.": (
        "Cualquier modificación posterior a la firma invalida esta firma."
    ),
    "Approved by": "Aprobado por",
    "Assessed": "Evaluadas",
    "Assessed {assessed}; not applicable {not_applicable}; not enough information {insufficient}; "
    "pending review {pending}. ": (
        "Evaluadas {assessed}; no aplica {not_applicable}; información insuficiente {insufficient}; "
        "pendientes de revisión {pending}. "
    ),
    "Assessment": "Evaluación",
    "Assessment status": "Estado de la evaluación",
    "Average current": "Promedio actual",
    "Average current {current}, average target {target}, {below} below target.": (
        "Promedio actual {current}, promedio objetivo {target}, {below} por debajo del objetivo."
    ),
    "Average target": "Promedio objetivo",
    "Based on {questions}, which covers: {covered}": "Se basa en {questions}, que cubre: {covered}",
    "Basis": "Base",
    "Below target": "Por debajo del objetivo",
    "Change": "Cambio",
    "Check": "Verificación",
    "Completed": "Completada",
    "Compliance": "Cumplimiento",
    "Consultant": "Consultor",
    "Control": "Control",
    "Controls compared": "Controles comparados",
    "Controls in scope": "Controles en el alcance",
    "Coverage": "Cobertura",
    "Current": "Actual",
    "Current compliance": "Cumplimiento actual",
    "DEMO DATA — not a real assessment": "DATOS DE DEMOSTRACIÓN — no es una evaluación real",
    "Effort": "Esfuerzo",
    "Evidence pending validation: this status relies on a statement that has not yet been verified.": (
        "Evidencia pendiente de validación: este estado se basa en una declaración que aún no ha sido verificada."
    ),
    "Evidence to close: {evidence}. Basis: reviewed result version {version} ({basis}).": (
        "Evidencia para cerrar: {evidence}. Base: versión {version} del resultado revisado ({basis})."
    ),
    "Exclusions": "Exclusiones",
    "Final results": "Resultados finales",
    "Final results with evidence pending": "Resultados finales con evidencia pendiente",
    "Finalized by: {who}": "Finalizado por: {who}",
    "Finding": "Hallazgo",
    "Framework": "Marco",
    "Function": "Función",
    "Gap": "Brecha",
    "Generated {when}": "Generado {when}",
    "Implemented": "Implementado",
    "Justification": "Justificación",
    "Key ID: {key}": "ID de la clave: {key}",
    "Knowledge base version": "Versión de la base de conocimiento",
    "Left out:": "Quedó por fuera:",
    "NIST CSF 2.0 Assessment Report": "Informe de evaluación NIST CSF 2.0",
    "Name": "Nombre",
    "No Microsoft 365 configuration has been collected.": (
        "No se ha recolectado configuración de Microsoft 365."
    ),
    "No compared control changed status.": "Ningún control comparado cambió de estado.",
    "No evidence on file.": "No hay evidencia registrada.",
    "No exclusions.": "No hay exclusiones.",
    "No items pending review.": "No hay elementos pendientes de revisión.",
    "No reviewed gaps are available.": "No hay brechas revisadas disponibles.",
    "No reviewed results yet.": "Aún no hay resultados revisados.",
    "No subcategories in scope.": "No hay subcategorías en el alcance.",
    "Not assessed": "No evaluado",
    "Not available": "No disponible",
    "Not classified": "Sin clasificar",
    "Not completed": "No completada",
    "Not implemented": "No implementado",
    "Only in the current assessment: ": "Solo en la evaluación actual: ",
    "Only in the previous assessment: ": "Solo en la evaluación anterior: ",
    "Organization": "Organización",
    "Outside the figure: {not_applicable} not applicable, {not_assessed} not assessed, "
    "{pending} pending review.": (
        "Fuera de la cifra: {not_applicable} no aplica, {not_assessed} no evaluados, "
        "{pending} pendientes de revisión."
    ),
    "Page {number}": "Página {number}",
    "Partially implemented": "Parcialmente implementado",
    "Pending review": "Pendiente de revisión",
    "Phase": "Fase",
    "Previous": "Anterior",
    "Previous assessment": "Evaluación anterior",
    "Previous compliance": "Cumplimiento anterior",
    "Priorities, risk classifications and remediation templates are provisional until Aligo confirms "
    "them. Recommendations require consultant review.": (
        "Las prioridades, las clasificaciones de riesgo y las plantillas de remediación son provisionales "
        "hasta que Aligo las confirme. Las recomendaciones requieren revisión de un consultor."
    ),
    "Priority": "Prioridad",
    "Priority rationale: {reason}": "Justificación de la prioridad: {reason}",
    "Priority: {priority}. Risks: {risks}.": "Prioridad: {priority}. Riesgos: {risks}.",
    "Quick wins (Critical or High priority, short term) first, then strategic actions. Phases and "
    "effort are provisional estimates from the remediation templates ({rules}); owner and due date "
    "are not set yet.": (
        "Primero los logros rápidos (prioridad Crítica o Alta, corto plazo) y luego las acciones "
        "estratégicas. Las fases y el esfuerzo son estimaciones provisionales a partir de las "
        "plantillas de remediación ({rules}); el responsable y la fecha límite aún no están definidos."
    ),
    "Reason": "Motivo",
    "Reason not assessed: {reason}": "Motivo por el que no se evaluó: {reason}",
    "Recommendation: {task}": "Recomendación: {task}",
    "Remediation: needs human review.": "Remediación: requiere revisión humana.",
    "Report version: {version}": "Versión del informe: {version}",
    "Result": "Resultado",
    "Results marked “evidence pending” were accepted by an Aligo consultant on the basis of the "
    "participant's statement; the supporting evidence has not been validated yet.": (
        "Los resultados marcados con “evidencia pendiente” fueron aceptados por un consultor de Aligo "
        "con base en la declaración del participante; la evidencia de soporte aún no ha sido validada."
    ),
    "Results marked “partially assessed” rest on a question that covers only part of the "
    "subcategory; what was left out is listed under each one (Aligo's condition on the scope).": (
        "Los resultados marcados como “evaluada parcialmente” se basan en una pregunta que cubre solo "
        "una parte de la subcategoría; lo que quedó por fuera se indica debajo de cada uno (condición "
        "de Aligo sobre el alcance)."
    ),
    "Reviewed by": "Revisado por",
    "Rule (provisional)": "Regla (provisional)",
    "Sector": "Sector",
    "Signed: {when}": "Firmado: {when}",
    "Size": "Tamaño",
    "Snapshot of {tenant}collected {when} from {source}. These results are evidence for the listed "
    "subcategories; they do not set the control status.": (
        "Captura de {tenant}recolectada el {when} desde {source}. Estos resultados son evidencia para "
        "las subcategorías indicadas; no definen el estado del control."
    ),
    "Started": "Iniciada",
    "Status": "Estado",
    "Target": "Objetivo",
    "This assessment covers {count} NIST CSF 2.0 subcategories. Only results reviewed by an Aligo "
    "consultant are presented as final.": (
        "Esta evaluación cubre {count} subcategorías del NIST CSF 2.0. Solo los resultados revisados "
        "por un consultor de Aligo se presentan como finales."
    ),
    "This report contains {count} control(s) pending expert review. They are listed separately and "
    "are not presented as final results.": (
        "Este informe contiene {count} control(es) pendientes de revisión experta. Se listan por "
        "separado y no se presentan como resultados finales."
    ),
    "Unavailable (no Implemented, Partially implemented or Not implemented final result yet)": (
        "No disponible (aún no hay resultados finales Implementado, Parcialmente implementado o "
        "No implementado)"
    ),
    "Verification ID: {id}": "ID de verificación: {id}",
    "Verify this report": "Verificar este informe",
    "What to do: {description}": "Qué hacer: {description}",
    "[Uploaded file] {name} ({type}, {size}, uploaded {when})": (
        "[Archivo cargado] {name} ({type}, {size}, cargado el {when})"
    ),
    "accepted": "aceptado",
    "added after the review": "agregado después de la revisión",
    "consultant version": "versión del consultor",
    "severity pending": "severidad pendiente",
    "{change} percentage points": "{change} puntos porcentuales",
    "{common} in both assessments, {changed} changed status": (
        "{common} en ambas evaluaciones, {changed} cambiaron de estado"
    ),
    "{compliance}; completed {date}": "{compliance}; completada el {date}",
    "{number}. Comparison with {title}": "{number}. Comparación con {title}",
    "{pct}% (score {numerator} of {denominator} eligible final results)": (
        "{pct} % (puntaje {numerator} de {denominator} resultados finales elegibles)"
    ),
    "{quick} quick win(s), {strategic} strategic action(s), {decision} needing a consultant decision.": (
        "{quick} logro(s) rápido(s), {strategic} acción(es) estratégica(s), {decision} que requieren "
        "decisión de un consultor."
    ),
    "{title} (completed {date})": "{title} (completada el {date})",
    # --- Labels: statuses, priorities, risks, maturity, roadmap, checks ----------------------
    "Accounts inactive for 90+ days": "Cuentas inactivas por más de 90 días",
    "Aligo consultant": "Consultor de Aligo",
    "Awaiting expert review": "En espera de revisión experta",
    "Awaiting review": "En espera de revisión",
    "Critical": "Crítica",
    "Declined": "Empeoró",
    "Detect": "Detectar",
    "Documented": "Documentado",
    "Draft": "Borrador",
    "Extreme": "Extrema",
    # AGRC-162 (#156): the fourth Microsoft 365 check.
    "Accounts without an MFA method": "Cuentas sin método de MFA",
    # AGRC-279: the certificate signature stamp.
    "<b>Digitally signed on behalf of Aligo</b>": "<b>Firmado digitalmente en nombre de Aligo</b>",
    "Approved by: {name}": "Aprobado por: {name}",
    # AGRC-276: the consultant's priority review.
    "A consultant reviewed the priority of the gaps marked below for this assessment; the other priorities are still provisional.": (
        "Un consultor revisó la prioridad de las brechas marcadas abajo para esta evaluación; las demás prioridades siguen siendo provisionales."
    ),
    "Priority confirmed by a consultant for this assessment.": (
        "Prioridad confirmada por un consultor para esta evaluación."
    ),
    # AGRC-281: recommendations by risk level.
    "Recommendations by risk level": "Recomendaciones por nivel de riesgo",
    "Risk level": "Nivel de riesgo",
    "Recommendation": "Recomendación",
    "Mitigates": "Mitiga",
    "Cross-cutting: also relevant to {codes}": "Transversal: también es relevante para {codes}",
    "Each recommendation is listed under the most severe risk of its gap. Mitigates: the specific risk of the gap, then the risk categories from Aligo's list that decide the level. Cross-cutting: its knowledge-base question also maps to another gap of this assessment (provisional mappings).": (
        "Cada recomendación aparece bajo el riesgo más grave de su brecha. Mitiga: el riesgo específico de la "
        "brecha y luego las categorías de riesgo de la lista de Aligo que definen el nivel. Transversal: su "
        "pregunta de la base de conocimiento también se relaciona con otra brecha de esta evaluación "
        "(relaciones provisionales)."
    ),
    "Without a recommendation (a consultant decides): {codes}.": (
        "Sin recomendación (decide un consultor): {codes}."
    ),
    "Extreme risk": "Riesgo extremo",
    "High risk": "Riesgo alto",
    "Medium risk": "Riesgo medio",
    "Low risk": "Riesgo bajo",
    "Risk severity pending Aligo": "Severidad del riesgo pendiente de Aligo",
    "No risk named": "Sin riesgo nombrado",
    "No risk from Aligo's list fits this gap": "Ningún riesgo de la lista de Aligo aplica a esta brecha",
    "Fail": "No cumple",
    "Govern": "Gobernar",
    "High": "Alta",
    "Identify": "Identificar",
    "Improper assignment of privileged functions": "Asignación indebida de funciones privilegiadas",
    "Improved": "Mejoró",
    "In progress": "En curso",
    "Low": "Baja",
    "MFA is required for all users": "MFA obligatorio para todos los usuarios",
    "Managed": "Gestionado",
    "Maturity uses Aligo's five-level scale (1 Performed to 5 Optimizing), an industry convention: "
    "NIST does not define maturity levels. Levels derived by rule:maturity-0.1 and the default "
    "target are provisional until Aligo confirms them. Levels 4 and 5 are only set by a consultant.": (
        "La madurez usa la escala de cinco niveles de Aligo (1 Realizado a 5 Optimizado), una "
        "convención de la industria: el NIST no define niveles de madurez. Los niveles derivados por "
        "rule:maturity-0.1 y el objetivo por defecto son provisionales hasta que Aligo los confirme. "
        "Los niveles 4 y 5 solo los asigna un consultor."
    ),
    "Medium": "Media",
    "Microsoft Graph": "Microsoft Graph",
    "Modified by reviewer — consultant version pending": (
        "Modificado por el revisor — versión del consultor pendiente"
    ),
    "Needs a consultant decision": "Requiere decisión de un consultor",
    "No recommendation yet: a consultant decides what to do about this gap.": (
        "Aún no hay recomendación: un consultor decide qué hacer con esta brecha."
    ),
    "Not applicable": "No aplica",
    "Not comparable": "No comparable",
    "Not enough information": "Información insuficiente",
    "Not performed": "No realizado",
    "Not yet assessed": "Aún no evaluado",
    "Not yet verified by Aligo": "Aún no verificado por Aligo",
    "Number of Global Administrators": "Número de administradores globales",
    "Optimizing": "Optimizado",
    "Partially assessed": "Evaluada parcialmente",
    "Pass": "Cumple",
    "Performed": "Realizado",
    "Privilege escalation": "Escalamiento de privilegios",
    "Protect": "Proteger",
    "Quantitatively Managed": "Gestionado cuantitativamente",
    "Quick win": "Logro rápido",
    "Recover": "Recuperar",
    "Rejected by reviewer — consultant version pending": (
        "Rechazado por el revisor — versión del consultor pendiente"
    ),
    "Respond": "Responder",
    "Sample data (not a real tenant)": "Datos de ejemplo (no es un tenant real)",
    "Strategic action": "Acción estratégica",
    "System compromise": "Compromiso del sistema",
    "Unauthorized access": "Acceso no autorizado",
    "Unchanged": "Sin cambio",
    "Verified by Aligo": "Verificado por Aligo",
    "accepted agent result": "resultado del agente aceptado",
    "Short term": "Corto plazo",
    "Mid term": "Mediano plazo",
    "Long term": "Largo plazo",
    "People": "Personas",
    "Process": "Procesos",
    "Technology": "Tecnología",
    "Compliance = (Implemented + 0.5 × Partially implemented) / (Implemented + Partially implemented "
    "+ Not implemented), over final reviewed results only. Not applicable exclusions, Not assessed "
    "results and controls pending review are left out of both numerator and denominator and are "
    "reported next to the figure.": (
        "Cumplimiento = (Implementado + 0,5 × Parcialmente implementado) / (Implementado + "
        "Parcialmente implementado + No implementado), solo sobre resultados finales revisados. Las "
        "exclusiones No aplica, los resultados No evaluado y los controles pendientes de revisión "
        "quedan fuera del numerador y del denominador y se reportan junto a la cifra."
    ),
    # --- Classification rules: priority rationale ---------------------------------------------
    "An approved and communicated security policy is the basis that the other controls depend on "
    "(guide, section 1: priority rises with how many controls depend on it).": (
        "Una política de seguridad aprobada y comunicada es la base de la que dependen los demás "
        "controles (guía, sección 1: la prioridad sube según cuántos controles dependen de ella)."
    ),
    "Authentication of administrator accounts governs privileged access (guide, section 1: High).": (
        "La autenticación de las cuentas de administrador controla el acceso privilegiado (guía, "
        "sección 1: Alta)."
    ),
    "Categorizing and prioritizing incidents makes the most serious ones handled first; it refines "
    "an existing response (guide, section 1: Medium).": (
        "Categorizar y priorizar los incidentes hace que los más graves se atiendan primero; mejora "
        "una respuesta existente (guía, sección 1: Media)."
    ),
    "Checking restored systems before they are used again prevents bringing back a compromised "
    "system (guide, section 1: Medium).": (
        "Verificar los sistemas restaurados antes de volver a usarlos evita reincorporar un sistema "
        "comprometido (guía, sección 1: Media)."
    ),
    "Confirming identities before issuing accounts, and avoiding shared logins, is access "
    "management (guide, section 1: High).": (
        "Confirmar la identidad antes de entregar cuentas, y evitar los usuarios compartidos, es "
        "gestión de accesos (guía, sección 1: Alta)."
    ),
    "Defined escalation makes sure serious incidents reach the people who must act; it refines an "
    "existing response (guide, section 1: Medium).": (
        "Un escalamiento definido asegura que los incidentes graves lleguen a quienes deben actuar; "
        "mejora una respuesta existente (guía, sección 1: Media)."
    ),
    "Devices that are not inventoried cannot be patched, protected or monitored, so most other "
    "controls depend on the hardware inventory (guide, section 1).": (
        "Los dispositivos que no están inventariados no se pueden actualizar, proteger ni monitorear, "
        "por eso la mayoría de los demás controles dependen del inventario de hardware (guía, sección 1)."
    ),
    "Encryption at rest limits what a lost device or copied storage exposes; it extends existing "
    "protection (guide, section 1: Medium).": (
        "El cifrado en reposo limita lo que expone un dispositivo perdido o un almacenamiento copiado; "
        "amplía una protección existente (guía, sección 1: Media)."
    ),
    "Encryption in transit keeps data from being read on the network; it extends existing "
    "protection (guide, section 1: Medium).": (
        "El cifrado en tránsito evita que los datos se lean en la red; amplía una protección existente "
        "(guía, sección 1: Media)."
    ),
    "Identity and credential lifecycle, including disabling accounts of people who leave, is access "
    "management (guide, section 1: High).": (
        "El ciclo de vida de identidades y credenciales, incluida la desactivación de las cuentas de "
        "quienes se retiran, es gestión de accesos (guía, sección 1: Alta)."
    ),
    "Knowing which sensitive data the organization holds, where and who owns it, decides what has "
    "to be protected; it extends the asset inventory (guide, section 1: Medium).": (
        "Saber qué datos sensibles tiene la organización, dónde están y quién es su responsable define "
        "qué hay que proteger; amplía el inventario de activos (guía, sección 1: Media)."
    ),
    "Least privilege and periodic access review are privileged account restriction and account "
    "audit (guide, section 1: High).": (
        "El mínimo privilegio y la revisión periódica de accesos son restricción de cuentas "
        "privilegiadas y auditoría de cuentas (guía, sección 1: Alta)."
    ),
    "Monitoring endpoints and email for malicious activity is monitoring and alerting (guide, "
    "section 1: Medium).": (
        "Monitorear los equipos y el correo en busca de actividad maliciosa es monitoreo y alertas "
        "(guía, sección 1: Media)."
    ),
    "Monitoring sign-ins and administrator actions is log monitoring and alerting (guide, section "
    "1: Medium).": (
        "Monitorear los inicios de sesión y las acciones de administradores es monitoreo de registros "
        "y alertas (guía, sección 1: Media)."
    ),
    "Network monitoring and alerting (guide, section 1: log monitoring and alerting is Medium).": (
        "Monitoreo y alertas de red (guía, sección 1: el monitoreo de registros y las alertas son de "
        "prioridad Media)."
    ),
    "Ranking assets by criticality directs protection to where it matters most; it refines an "
    "existing inventory (guide, section 1: Medium).": (
        "Clasificar los activos por criticidad dirige la protección a donde más importa; mejora un "
        "inventario existente (guía, sección 1: Media)."
    ),
    "Restoring systems in order of business criticality limits how long critical services stay "
    "down (guide, section 1: Medium). No risk name in Aligo's list describes an outage, so no risk "
    "is assigned until Aligo confirms one (decisions form, Q3).": (
        "Restaurar los sistemas según su criticidad para el negocio limita el tiempo que los servicios "
        "críticos permanecen caídos (guía, sección 1: Media). Ningún riesgo de la lista de Aligo "
        "describe una interrupción, por eso no se asigna riesgo hasta que Aligo confirme uno "
        "(formulario de decisiones, P3)."
    ),
    "Reviewing the policy keeps an existing control current (guide, section 1: Medium, it extends an "
    "existing capability).": (
        "Revisar la política mantiene vigente un control existente (guía, sección 1: Media, amplía una "
        "capacidad existente)."
    ),
    "Software and services that are not inventoried, cloud and SaaS included, escape patching and "
    "supplier oversight, and other controls depend on the inventory (guide, section 1).": (
        "El software y los servicios que no están inventariados, incluidos los de nube y SaaS, quedan "
        "fuera de las actualizaciones y del control de proveedores, y otros controles dependen del "
        "inventario (guía, sección 1)."
    ),
    "Starting recovery before an incident is contained can bring a compromised system back; the "
    "criteria refine an existing response (guide, section 1: Medium).": (
        "Iniciar la recuperación antes de contener un incidente puede reincorporar un sistema "
        "comprometido; los criterios mejoran una respuesta existente (guía, sección 1: Media)."
    ),
    "Triaging incident reports decides whether a compromise is caught early; it acts on what "
    "monitoring finds (guide, section 1: Medium).": (
        "Clasificar los reportes de incidentes define si un compromiso se detecta a tiempo; actúa sobre "
        "lo que encuentra el monitoreo (guía, sección 1: Media)."
    ),
    "Without separate, working backups, a ransomware or destructive attack can make data "
    "permanently unrecoverable, and every recovery depends on them (guide, section 1: Critical, a "
    "foundational control).": (
        "Sin copias de respaldo separadas y funcionales, un ataque de ransomware o destructivo puede "
        "dejar los datos irrecuperables de forma permanente, y toda recuperación depende de ellas "
        "(guía, sección 1: Crítica, un control fundamental)."
    ),
    # --- Partial coverage (AGRC-277) ----------------------------------------------------------
    "An agreed order for restoring systems, based on how critical they are, exists and is followed (Ex1).": (
        "Existe y se sigue un orden acordado para restaurar los sistemas, según su criticidad (Ej1)."
    ),
    "How the response strategy for an active incident is chosen, balancing a quick recovery against "
    "a fuller investigation (Ex3).": (
        "Cómo se elige la estrategia de respuesta para un incidente activo, equilibrando una "
        "recuperación rápida frente a una investigación más completa (Ej3)."
    ),
    "Incidents are classified by type and severity, and the most serious are handled first (Ex1, Ex2).": (
        "Los incidentes se clasifican por tipo y severidad, y los más graves se atienden primero (Ej1, Ej2)."
    ),
    "Recovery time and recovery point objectives (RTO/RPO) in the recovery plan (Aligo, Q2).": (
        "Los objetivos de tiempo y punto de recuperación (RTO/RPO) en el plan de recuperación (Aligo, P2)."
    ),
    "The incident response plan says when an incident moves from containment to recovery, and who "
    "decides (Ex1).": (
        "El plan de respuesta a incidentes indica cuándo un incidente pasa de la contención a la "
        "recuperación, y quién lo decide (Ej1)."
    ),
    "The last real recovery or exercise, with its date and result (Aligo, Q2).": (
        "La última recuperación real o simulacro, con su fecha y resultado (Aligo, P2)."
    ),
    "Whether escalation happens as written: the question asks only whether it is written down.": (
        "Si el escalamiento ocurre como está escrito: la pregunta solo indaga si está documentado."
    ),
    "Whether planned recovery actions change when needs and resources are reassessed (Ex2).": (
        "Si las acciones de recuperación planeadas cambian cuando se reevalúan las necesidades y los "
        "recursos (Ej2)."
    ),
    "Whether the operational disruption that recovery can cause is taken into account (Ex2).": (
        "Si se tiene en cuenta la interrupción operativa que puede causar la recuperación (Ej2)."
    ),
    "Whether the status of every ongoing incident is tracked and validated (Ex1).": (
        "Si se hace seguimiento y se valida el estado de cada incidente en curso (Ej1)."
    ),
    "Who must be told about a serious incident, and how quickly, is written down (Ex2).": (
        "Está documentado a quién se debe informar de un incidente grave, y en cuánto tiempo (Ej2)."
    ),
    **REMEDIATION_ES,
    **REMEDIATION_ISSUES_ES,
}


# Rule reasons built from a template (AGRC-275). Keyed by the English template in
# risk_classification.py; translate_text() matches the filled-in sentence against it.
TEMPLATES_ES = {
    # AGRC-276: the rationale of a priority a consultant changed (app/services/gaps.py). The
    # priorities and the rule's reason are translated; the consultant's reason stays as written.
    "Changed by a consultant from {rule_priority} to {priority}: {reason} Rule: {rule_reason}": (
        "Cambiada por un consultor de {rule_priority} a {priority}: {reason} Regla: {rule_reason}"
    ),
    (
        "The MFA gap affects only regular, non-privileged users: administrator accounts use MFA "
        "({privileged}: implemented) and other staff are not fully covered ({staff}: {staff_status}). "
        "Aligo, 7 December 2026 (decisions form, Q3): if the MFA gap affects only regular, "
        "non-privileged users, priority is Medium."
    ): (
        "La brecha de MFA afecta solo a usuarios regulares sin privilegios: las cuentas de "
        "administrador usan MFA ({privileged}: implementado) y el resto del personal no está "
        "cubierto por completo ({staff}: {staff_status}). Aligo, 7 de diciembre de 2026 "
        "(formulario de decisiones, P3): si la brecha de MFA afecta solo a usuarios regulares sin "
        "privilegios, la prioridad es Media."
    ),
}

# Answer statuses as they appear inside those reasons (underscores replaced by spaces).
STATUS_VALUES_ES = {
    "implemented": "implementado",
    "partially implemented": "parcialmente implementado",
    "not implemented": "no implementado",
    "not applicable": "no aplica",
}
