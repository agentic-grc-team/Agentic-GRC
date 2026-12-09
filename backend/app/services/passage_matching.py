"""Passages of uploaded documents that are relevant to the controls of an assessment (HU-12).

The text extracted from each evidence file is split into passages (paragraphs, or groups of
wrapped lines), and every passage is scored against every in-scope control with a fixed list of
English and Spanish terms per control. A match names the file, where the passage is (page,
section and character range in the extracted text), a literal excerpt, the terms that matched
and a confidence.

The matcher is deterministic and lexical: no model call, the same text always gives the same
matches, and every match can be explained by the terms it lists. It runs on demand, so matches
are never stale and nothing is stored; MATCHER_VERSION tells one matcher apart from the next.

A match only says that a passage is about a control. It is not evidence that the control is
implemented: a policy proves intent, not implementation (Aligo's evidence rubric), and only a
consultant verifies evidence. Matches are suggestions for the consultant (link the file to the
control) and the input of HU-13 (answer proposals that the representative confirms).
"""

import re
import unicodedata
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import AssessmentControl, EvidenceControlLink, EvidenceFile

MATCHER_VERSION = "lexical-0.5"

# A match needs at least one core term. With only one core term the confidence is
# MIN_MATCH_CONFIDENCE; each further core or supporting term raises it.
MIN_MATCH_CONFIDENCE = 0.55
MAX_CONFIDENCE = 0.95
EXCERPT_MAX_CHARS = 300
MAX_MATCHES_PER_FILE_AND_CONTROL = 3

# A passage grows line by line until it reaches this length, then the next line starts a new one.
PASSAGE_TARGET_CHARS = 700
PAGE_BREAK = "\f"


@dataclass(frozen=True)
class ControlTerms:
    core: tuple[str, ...]
    supporting: tuple[str, ...]
    # Words that say the passage is about IT or security. When a control has them, a passage
    # matches only if one of them is in the passage or its heading: "inventario de equipos" or
    # "escalar a la gerencia" is a control's practice only in an IT or security text, not in a
    # facilities inventory or a customer-service policy. Empty: no such condition.
    context: tuple[str, ...] = ()


# Context words (ControlTerms.context) shared by several csf-0.3 controls. They are deliberately
# narrower than the topic: "seguridad" alone is also occupational safety ("seguridad y salud en el
# trabajo"), "politica de seguridad" also the health-and-safety policy, and "recuperacion" also
# debt collection ("recuperacion de cartera").
_IT_CONTEXT = (
    "ti",
    "tecnologia",
    "tecnologico",
    "tecnologica",
    "informatica",
    "informatico",
    "sistemas",
    "computo",
    "computador",
    "portatil",
    "servidor",
    "software",
    "hardware",
    "aplicacion",
    "licencia",
    "dispositivo",
    "red",
    "nube",
    "saas",
    "cmdb",
    "configuration management database",
    "intune",
    "information technology",
    "it asset",
    "it equipment",
    "laptop",
    "server",
    "computer",
    "device",
    "application",
    "license",
    "network",
    "cloud",
)
_SECURITY_CONTEXT = (
    "seguridad de la informacion",
    "seguridad informatica",
    "seguridad digital",
    "ciberseguridad",
    "incidente de seguridad",
    "evento de seguridad",
    "respuesta a incidentes",
    "brecha de seguridad",
    "fuga de informacion",
    "acceso no autorizado",
    "csirt",
    "colcert",
    # Not "security" alone: it is also physical security ("the security guard").
    "information security",
    "it security",
    "security incident",
    "security event",
    "security alert",
    "security team",
    "security operations",
    "cybersecurity",
    "cyber",
    "incident response",
    "breach",
    "unauthorized access",
    "malware",
    "ransomware",
    "phishing",
)
_SECURITY_POLICY_CONTEXT = (
    "politica de seguridad de la informacion",
    "politica de seguridad informatica",
    "politica de seguridad digital",
    "politica de ciberseguridad",
    "seguridad de la informacion",
    "ciberseguridad",
    "information security",
    "security policy",
    "cybersecurity",
)
_ACTIVITY_CONTEXT = (
    "auditoria",
    "inicio de sesion",
    "administrador",
    "privilegiado",
    "directorio activo",
    "acceso",
    "cuenta",
    "alerta",
    "seguridad de la informacion",
    "audit",
    "log",
    "sign in",
    "login",
    "administrator",
    "privileged",
    "active directory",
    "microsoft 365",
    "access",
    "account",
    "alert",
    "security",
    "siem",
    # The round-the-clock monitoring services of question LOG-02, which also maps to DE.CM-03.
    "security operations center",
    "centro de operaciones de seguridad",
    "managed detection",
    "mdr",
    "security monitoring service",
    "servicio de monitoreo de seguridad",
    "monitoreo 24 7",
    "monitoring 24 7",
    "24 7 monitoring",
)
_DATA_CONTEXT = (
    "copia",
    "dato",
    "informacion",
    "sistema",
    "servidor",
    "base de datos",
    "nube",
    "archivo",
    "disco",
    "cinta",
    "restaurar",
    "restauracion",
    "copy",
    "data",
    "system",
    "server",
    "database",
    "cloud",
    "file",
    "disk",
    "tape",
    "restore",
    "offline",
    "offsite",
)
_RECOVERY_CONTEXT = (
    "desastre",
    "sistema",
    "servidor",
    "aplicacion",
    "dato",
    "ti",
    "tecnologia",
    "continuidad",
    "incidente",
    "servicio critico",
    "rto",
    "rpo",
    "disaster",
    "system",
    "server",
    "application",
    "data",
    "continuity",
    "incident",
    "critical service",
)


# Terms are written lower case and without accents; the text is folded the same way before
# matching, so "Autenticación" matches "autenticacion". A core term on its own is enough for a
# match; supporting terms only raise the confidence of a passage that already has a core term.
CONTROL_TERMS = {
    "PR.AA-01": ControlTerms(
        core=(
            "offboarding",
            "leaver",
            "employee leaving",
            "employee leaves",
            "deprovisioning",
            "deprovision",
            "disable the account",
            "disable their account",
            "disabled account",
            "disable accounts",
            "account is disabled",
            "accounts are disabled",
            "revoke access",
            "access revocation",
            "account removal",
            "identity lifecycle",
            "joiner mover leaver",
            "desvinculacion",
            "baja de usuario",
            "baja del empleado",
            "retiro del empleado",
            "revocacion de acceso",
            "deshabilitar la cuenta",
            "cuenta deshabilitada",
            "ciclo de vida de la identidad",
            "cuenta se deshabilita",
            "se deshabilita la cuenta",
            "desactivar la cuenta",
            "desactiva la cuenta",
            "desactivar el usuario",
            "desactiva el usuario",
            "usuario se desactiva",
            "inhabilitar la cuenta",
            "inhabilita la cuenta",
            "revocar el acceso",
            "revocan los accesos",
            "revocar todos los accesos",
            "revocan todos los accesos",
        ),
        # "termination of employment" is supporting only: policies also use it for disciplinary action.
        supporting=(
            "termination of employment",
            "employee termination",
            "human resources",
            "hr",
            "last working day",
            "last day",
            "employee",
            "contractor",
            "within 24 hours",
            "same day",
            "recursos humanos",
            "empleado",
            "contratista",
            "ultimo dia",
            # Supporting only, like "termination of employment": also used for suppliers and payroll
            # ("retiro de personal" also covers severance, "liquidar las prestaciones").
            "terminacion del contrato",
            "retiro de personal",
            "retiro del colaborador",
            "fin de la relacion laboral",
            "finalizar la relacion laboral",
            "talento humano",
            "colaborador",
            "paz y salvo",
            "mismo dia",
            "24 horas",
        ),
    ),
    "PR.AA-03": ControlTerms(
        core=(
            "multi factor authentication",
            "multifactor authentication",
            "mfa",
            "two factor authentication",
            "2fa",
            "second factor",
            "two step verification",
            "conditional access",
            "autenticacion multifactor",
            "autenticacion de doble factor",
            "doble factor",
            "segundo factor",
            "verificacion en dos pasos",
            "acceso condicional",
            "autenticacion de dos factores",
            "autenticacion en dos pasos",
            "doble autenticacion",
            "factor adicional de autenticacion",
        ),
        supporting=(
            "administrator",
            "admin account",
            "administrative account",
            "privileged account",
            "privileged access",
            "privileged role",
            "authenticator",
            "hardware key",
            "security key",
            "fido2",
            "break glass",
            "administrador",
            "cuenta privilegiada",
            "acceso privilegiado",
            "rol de administrador",
            "llave de seguridad",
            # Supporting only: a verification code or token is also used for orders and banking.
            "codigo de verificacion",
            "token",
        ),
    ),
    "PR.AA-05": ControlTerms(
        core=(
            "access review",
            "user access review",
            "access recertification",
            # Recertification alone is also used for skills and training ("recertificación de
            # competencias"), so the terms say it is about access.
            "recertification of access",
            "review of access rights",
            "access rights review",
            "entitlement review",
            "privilege review",
            "review the access privileges",
            "review of access privileges",
            "re evaluate the access privileges",
            "least privilege",
            "need to know",
            "revision de accesos",
            "revision de permisos",
            "recertificacion de accesos",
            "recertificacion de permisos",
            "recertificacion de usuarios",
            "minimo privilegio",
            "privilegio minimo",
            "necesidad de conocer",
            # "Permisos" alone also means leave ("permisos de vacaciones"), so the review terms say whose.
            "revisan los permisos de los usuarios",
            "revisan los permisos de acceso",
            "revisar los permisos de acceso",
            "revision de privilegios",
            "revisan los privilegios",
            "privilegios de acceso se revisan",
            "recertifican los accesos",
            "recertificar los accesos",
            "recertifican los permisos de acceso",
        ),
        supporting=(
            "quarterly",
            "annually",
            "semiannual",
            "periodic",
            "permissions",
            "access rights",
            "entitlements",
            "role based access",
            "rbac",
            "separation of duties",
            "segregation of duties",
            "system owner",
            "trimestral",
            "anual",
            "periodica",
            "permisos",
            "segregacion de funciones",
            "semestral",
            "dueno del sistema",
            "duenos de los sistemas",
            "propietario del sistema",
            "jefe de area",
        ),
    ),
    # --- csf-0.3 (AGRC-172 follow-up). Core terms name the practice the question asks about; words
    # that only set the scene (laptop, incident, policy, quarterly) are supporting. A term used in
    # another sense in policy text is written as a longer phrase, and the comment says why.
    "ID.AM-01": ControlTerms(
        core=(
            "hardware inventory",
            "inventory of hardware",
            "device inventory",
            "inventory of devices",
            "equipment inventory",
            "inventory of computers",
            # Hardware and software together: a generic asset inventory or CMDB is also ID.AM-02.
            "asset inventory",
            "inventory of assets",
            "cmdb",
            "configuration management database",
            "inventario de hardware",
            "inventario de equipos",
            "inventario de los equipos",
            "inventario de dispositivos",
            "inventario de computadores",
            "inventario de activos",
            "inventario tecnologico",
            "discovery report",
            "automatic discovery",
            "reporte de descubrimiento",
            "descubrimiento automatico",
            "hoja de vida de los equipos",
            "hoja de vida del equipo",
        ),
        supporting=(
            "laptop",
            "server",
            "workstation",
            "mobile device",
            "network device",
            "serial number",
            "owner",
            "last seen",
            "device management",
            "portatil",
            "computador",
            "servidor",
            "dispositivo movil",
            "numero de serie",
            "responsable",
            "actualizado",
        ),
        context=_IT_CONTEXT,
    ),
    "ID.AM-02": ControlTerms(
        core=(
            "software inventory",
            "inventory of software",
            "application inventory",
            "inventory of applications",
            "inventory of cloud services",
            "service inventory",
            "saas inventory",
            "saas subscription",
            "cloud subscription",
            "asset inventory",
            "inventory of assets",
            "cmdb",
            "configuration management database",
            "shadow it",
            "inventario de software",
            "inventario de aplicaciones",
            "inventario de servicios",
            "inventario de sistemas de informacion",
            "inventario de licencias",
            "inventario de activos",
            "inventario tecnologico",
            "discovery report",
            "automatic discovery",
            "reporte de descubrimiento",
            "descubrimiento automatico",
        ),
        supporting=(
            "software",
            "license",
            "saas",
            "cloud service",
            "subscription",
            "owner",
            "licencia",
            "servicio en la nube",
            "suscripcion",
            "aplicacion",
            "responsable",
            "dueno",
        ),
        context=_IT_CONTEXT,
    ),
    "ID.AM-05": ControlTerms(
        core=(
            "asset criticality",
            "criticality of assets",
            "criticality rating",
            "critical assets",
            "business impact analysis",
            "bia",
            "information classification",
            "classification of information",
            "data classification",
            "asset classification",
            "sensitivity label",
            "criticidad de los activos",
            "criticidad del activo",
            "activos criticos",
            "nivel de criticidad",
            "analisis de impacto al negocio",
            "analisis de impacto en el negocio",
            "clasificacion de la informacion",
            "clasificacion de activos",
            "etiquetado de la informacion",
            "etiqueta de clasificacion",
        ),
        supporting=(
            "confidential",
            "internal",
            "public",
            "critical",
            "impact",
            "priority",
            "confidencial",
            "uso interno",
            "publica",
            "critico",
            "impacto",
            "prioridad",
        ),
    ),
    "ID.AM-07": ControlTerms(
        core=(
            "data inventory",
            "inventory of data",
            "inventory of personal data",
            "information asset inventory",
            "inventory of information assets",
            "record of processing activities",
            "data map",
            "data mapping",
            "data owner",
            "inventario de datos",
            "inventario de datos personales",
            "inventario de informacion",
            "inventario de activos de informacion",
            "registro de actividades de tratamiento",
            # Colombia's register of personal-data databases (Ley 1581, SIC).
            "registro nacional de bases de datos",
            "rnbd",
            "mapa de datos",
            "propietario de la informacion",
            "dueno de la informacion",
        ),
        supporting=(
            "personal data",
            "customer data",
            "financial data",
            "sensitive data",
            "where it is stored",
            "owner",
            "datos personales",
            "datos de clientes",
            "datos financieros",
            "datos sensibles",
            "base de datos",
            "responsable del tratamiento",
            "habeas data",
        ),
    ),
    "PR.AA-02": ControlTerms(
        core=(
            "identity proofing",
            "identity verification",
            "verify the identity",
            "verify their identity",
            "confirm the identity",
            "identity is verified",
            "identity is confirmed",
            "shared account",
            "generic account",
            "shared login",
            "shared credentials",
            "individual account",
            "unique user id",
            "verificacion de identidad",
            "verificacion de la identidad",
            "verificar la identidad",
            "verifica la identidad",
            "validar la identidad",
            "valida la identidad",
            "validacion de identidad",
            "confirmar la identidad",
            "confirma la identidad",
            "identidad se verifica",
            "cuenta compartida",
            "cuenta generica",
            "usuario generico",
            "usuario compartido",
            "credenciales compartidas",
            "cuenta individual",
            "usuario unico",
            # "El usuario es personal e intransferible": each person signs in with their own account.
            "personal e intransferible",
        ),
        # "Personal account" is supporting only: policies also use it for private email accounts.
        supporting=(
            "personal account",
            "onboarding",
            "new hire",
            "access request",
            "approved",
            "manager",
            "hr record",
            "solicitud de acceso",
            "nuevo empleado",
            "aprobada",
            "jefe inmediato",
            "documento de identidad",
            "cedula",
        ),
    ),
    "PR.DS-01": ControlTerms(
        core=(
            "encryption at rest",
            "encrypted at rest",
            "data at rest",
            "disk encryption",
            "full disk encryption",
            "device encryption",
            "encrypted disk",
            "bitlocker",
            "filevault",
            "database encryption",
            "transparent data encryption",
            "storage encryption",
            "encryption status",
            "estado de cifrado",
            "key vault",
            "key management",
            "encryption keys",
            "cifrado en reposo",
            "encriptacion en reposo",
            "datos en reposo",
            "cifrado de disco",
            "cifrado del disco",
            "disco cifrado",
            "disco encriptado",
            "cifrado de la base de datos",
            "cifrado de base de datos",
            # "Clave" alone is also a password, so the key terms say what the key is for.
            "llaves de cifrado",
            "claves de cifrado",
            "gestion de llaves de cifrado",
            "gestion de claves de cifrado",
            "boveda de claves",
        ),
        supporting=(
            "encryption",
            "encrypted",
            "laptop",
            "mobile device",
            "lost or stolen",
            "intune",
            "aes",
            "cifrado",
            "cifrada",
            "encriptacion",
            "portatil",
            "dispositivo movil",
            "perdida o robo",
        ),
    ),
    "PR.DS-02": ControlTerms(
        core=(
            "data in transit",
            "encryption in transit",
            "encrypted in transit",
            "tls",
            "ssl",
            "transport layer security",
            "hsts",
            "https only",
            "only https",
            "redirect to https",
            "message encryption",
            "email encryption",
            "encrypted email",
            "sftp",
            "secure file transfer",
            "datos en transito",
            "cifrado en transito",
            "cifrado de las comunicaciones",
            "comunicacion cifrada",
            "conexion cifrada",
            "correo cifrado",
            "cifrado del correo",
            "cifrado de correo",
            "solo https",
            "unicamente https",
        ),
        # "https" and "vpn" are supporting only: a URL in a policy has "https", and a VPN is named
        # as an access route in access-control policies.
        supporting=(
            "https",
            "vpn",
            "encryption",
            "encrypted",
            "external parties",
            "email",
            "certificate",
            "website",
            "cifrado",
            "cifrada",
            "correo",
            "terceros",
            "certificado",
            "sitio web",
        ),
    ),
    "PR.DS-11": ControlTerms(
        core=(
            # Not "backup" alone: a person can be someone's backup ("each manager names a backup who
            # approves the requests in the HR system", "designa un backup que aprueba"). These say
            # that something is copied, or what kind of copy it is.
            "backups",
            "backup of",
            "backup copy",
            "backup job",
            "backup policy",
            "backup schedule",
            "backup software",
            "backup solution",
            "backup server",
            "backup system",
            "backup media",
            "backup retention",
            "daily backup",
            "nightly backup",
            "weekly backup",
            "monthly backup",
            "full backup",
            "incremental backup",
            "differential backup",
            "cloud backup",
            "offline backup",
            "offsite backup",
            "back up the",
            "back up all",
            "back up every",
            "backed up",
            "backup de",
            "el backup",
            "los backups",
            "data backup",
            "restore test",
            "restoration test",
            "test restore",
            "immutable copy",
            "offline copy",
            "offsite copy",
            "3 2 1 rule",
            "copia de seguridad",
            "copia de respaldo",
            # "Respaldo" alone also means backing ("con el respaldo de la gerencia").
            "respaldo de la informacion",
            "respaldo de informacion",
            "respaldo de datos",
            "respaldo de los datos",
            "prueba de restauracion",
            "restaurar las copias",
            "copia fuera de linea",
            "copia inmutable",
            "copia externa",
            "regla 3 2 1",
        ),
        supporting=(
            "daily",
            "weekly",
            "schedule",
            "retention",
            "offline",
            "offsite",
            "restore",
            "rpo",
            "diaria",
            "semanal",
            "retencion",
            "nube",
            "restaurar",
            "restauracion",
            "cinta",
        ),
        context=_DATA_CONTEXT,
    ),
    "DE.CM-01": ControlTerms(
        core=(
            "network monitoring",
            "monitoring of the network",
            "monitor the network",
            "intrusion detection",
            "intrusion prevention",
            "network traffic",
            "suspicious traffic",
            "firewall alert",
            "firewall log",
            "network alert",
            "alerta de red",
            "netflow",
            "network detection",
            "ndr",
            # Round-the-clock monitoring covers DE.CM-01, DE.CM-03 and DE.CM-09 (question LOG-02).
            "security operations center",
            "managed detection",
            "mdr",
            "alert handling",
            "security monitoring service",
            "manejo de alertas",
            "atencion de alertas",
            "servicio de monitoreo de seguridad",
            "monitoreo de la red",
            "monitoreo de red",
            "monitorear la red",
            "monitorea la red",
            "trafico de red",
            "monitoreo del trafico",
            "trafico sospechoso",
            "deteccion de intrusos",
            "deteccion de intrusiones",
            "prevencion de intrusos",
            "alerta del firewall",
            "registro del firewall",
            "log del firewall",
            # "registros de los firewalls": the plural article is a different word from "del".
            "registro de los firewall",
            "log de los firewall",
            "centro de operaciones de seguridad",
            "monitoreo 24 7",
            "monitoring 24 7",
            "24 7 monitoring",
        ),
        supporting=(
            "monitoring service",
            "servicio de monitoreo",
            "firewall",
            "network",
            "alert",
            "suspicious",
            "siem",
            "red",
            "alerta",
            "sospechoso",
            "perimetral",
            # Supporting only: "SOC 2" is also an audit report, which says nothing about monitoring.
            "soc",
        ),
    ),
    "DE.CM-03": ControlTerms(
        core=(
            "audit log",
            "unified audit log",
            "sign in log",
            "login monitoring",
            "user activity monitoring",
            "user activity",
            "administrator activity",
            "admin activity",
            "privileged activity",
            "unusual sign in",
            "risky sign in",
            "sign in alert",
            "alerta de inicio de sesion",
            "impossible travel",
            "siem",
            "security operations center",
            "managed detection",
            "mdr",
            "alert handling",
            "security monitoring service",
            "manejo de alertas",
            "atencion de alertas",
            "servicio de monitoreo de seguridad",
            "registro de auditoria",
            "log de auditoria",
            "pista de auditoria",
            "registro de inicio de sesion",
            "inicio de sesion inusual",
            "actividad de los usuarios",
            "actividad de usuario",
            "actividad de los administradores",
            "centro de operaciones de seguridad",
            "monitoreo 24 7",
            "monitoring 24 7",
            "24 7 monitoring",
        ),
        # Sign-in alone is supporting: an MFA policy names every sign-in without monitoring any.
        supporting=(
            "monitoring service",
            "servicio de monitoreo",
            "sign in",
            "login",
            "administrator",
            "microsoft 365",
            "active directory",
            "unusual",
            "alert",
            "inicio de sesion",
            "administrador",
            "inusual",
            "alerta",
            "directorio activo",
        ),
        context=_ACTIVITY_CONTEXT,
    ),
    "DE.CM-09": ControlTerms(
        core=(
            "endpoint protection",
            "endpoint detection",
            "edr",
            "xdr",
            "antivirus",
            "anti virus",
            "antimalware",
            "anti malware",
            "malware protection",
            "microsoft defender",
            "anti phishing",
            "antiphishing",
            "email filtering",
            "mail filter",
            "spam filter",
            "quarantined message",
            "malicious attachment",
            "siem",
            "security operations center",
            "managed detection",
            "mdr",
            "alert handling",
            "security monitoring service",
            "manejo de alertas",
            "atencion de alertas",
            "servicio de monitoreo de seguridad",
            "proteccion de endpoint",
            "proteccion del endpoint",
            "proteccion de punto final",
            # "Software malicioso" alone is supporting: a restored system is checked for it too (RC.RP-05).
            "proteccion contra software malicioso",
            "proteccion contra codigo malicioso",
            "proteccion contra malware",
            "filtro de correo",
            "filtrado de correo",
            "correo malicioso",
            "adjunto malicioso",
            "centro de operaciones de seguridad",
            "monitoreo 24 7",
            "monitoring 24 7",
            "24 7 monitoring",
        ),
        # "Phishing" alone is supporting: awareness training and phishing drills use it too.
        supporting=(
            "monitoring service",
            "servicio de monitoreo",
            "phishing",
            "malware",
            "software malicioso",
            "codigo malicioso",
            "alert",
            "quarantine",
            "computer",
            "server",
            "alerta",
            "cuarentena",
            "computador",
            "servidor",
        ),
    ),
    "GV.PO-01": ControlTerms(
        core=(
            "approved by management",
            "approved by senior management",
            "approved by the board",
            "policy is approved",
            "policy was approved",
            "policy has been approved",
            "approved information security policy",
            "policy acknowledgement",
            "policy acknowledgment",
            "acknowledge the policy",
            "accept the policy",
            "policy is communicated",
            "policy is published",
            "aprobada por la gerencia",
            "aprobada por la alta direccion",
            "aprobada por la junta directiva",
            "aprobada por el comite",
            "aprobacion de la alta direccion",
            "aprobacion de la gerencia",
            "politica aprobada",
            "politica es aprobada",
            "politica fue aprobada",
            "aprueba la politica",
            "aprobo la politica",
            "politica se comunica",
            "politica fue comunicada",
            "politica se publica",
            "politica fue publicada",
            # Colombian usage: a policy is "socializada" with the staff.
            "politica fue socializada",
            "se socializa la politica",
            "socializacion de la politica",
            "divulgacion de la politica",
            "comunicacion de la politica",
            "aceptacion de la politica",
            "acepta la politica",
            "constancia de lectura",
        ),
        supporting=(
            "information security policy",
            "security policy",
            "cybersecurity policy",
            "all staff",
            "all employees",
            "intranet",
            "onboarding",
            "politica de seguridad de la informacion",
            "politica de ciberseguridad",
            "todo el personal",
            "colaboradores",
            "induccion",
        ),
        context=_SECURITY_POLICY_CONTEXT,
    ),
    "GV.PO-02": ControlTerms(
        core=(
            "policy review",
            "review of the policy",
            "review of this policy",
            "review the policy",
            "policy is reviewed",
            "policies are reviewed",
            "policy will be reviewed",
            "policy shall be reviewed",
            "policy is updated",
            "policy version history",
            "version history of the policy",
            "policies are updated",
            "update the policy",
            "revision de la politica",
            "revisar la politica",
            "politica se revisa",
            "politica es revisada",
            "politica sera revisada",
            "politica debe ser revisada",
            "actualizacion de la politica",
            "actualizar la politica",
            "politica se actualiza",
            "historial de versiones de la politica",
            "politica sera actualizada",
        ),
        # "Reviewed and updated" is supporting only: inventories and plans are reviewed and updated too.
        supporting=(
            "reviewed and updated",
            "annually",
            "at least once a year",
            "new regulations",
            "changes",
            "version history",
            "revisada y actualizada",
            "anual",
            "anualmente",
            "una vez al ano",
            "cambios",
            "normativa",
            "historial de versiones",
            "control de versiones",
        ),
        context=_SECURITY_POLICY_CONTEXT,
    ),
    "RS.MA-02": ControlTerms(
        core=(
            "incident triage",
            "triage",
            "incident report",
            "incident reporting",
            "report an incident",
            "report a security incident",
            "report security incidents",
            "incident ticket",
            "validate the incident",
            "false positive",
            "reporte de incidente",
            "reporte de un incidente",
            "reportar un incidente",
            "reportar el incidente",
            "reportar cualquier incidente",
            "registro de incidente",
            "registro del incidente",
            "triaje",
            "validar el incidente",
            "validacion del incidente",
            "falso positivo",
        ),
        supporting=(
            "service desk",
            "help desk",
            "ticket",
            "suspicious",
            "confirm",
            "record",
            "mesa de ayuda",
            "mesa de servicio",
            "sospechoso",
            "confirmar",
            "registrar",
        ),
        context=_SECURITY_CONTEXT,
    ),
    "RS.MA-03": ControlTerms(
        core=(
            "incident classification",
            "classification of incidents",
            "incident severity",
            "severity of the incident",
            "severity matrix",
            "incident category",
            "incident priority",
            "incident prioritization",
            "prioritize incidents",
            "clasificacion de incidentes",
            "clasificacion del incidente",
            "severidad del incidente",
            "matriz de severidad",
            "categoria del incidente",
            "prioridad del incidente",
            "priorizacion de incidentes",
            "criticidad del incidente",
        ),
        # Severity levels alone are supporting: vulnerabilities and audit findings have them too.
        supporting=(
            "severity",
            "severity level",
            "priority",
            "critical",
            "high",
            "medium",
            "low",
            "severidad",
            "nivel de severidad",
            "prioridad",
            "critico",
            "alto",
            "medio",
            "bajo",
        ),
        context=_SECURITY_CONTEXT,
    ),
    "RS.MA-04": ControlTerms(
        # "Escalation" alone is also an attack ("privilege escalation", "escalada de privilegios"),
        # so the terms say what is escalated or to whom.
        core=(
            "incident escalation",
            "escalation matrix",
            "escalation procedure",
            "escalate the incident",
            "escalated to",
            "escalate to",
            "notify management",
            "inform management",
            "notify the regulator",
            "matriz de escalamiento",
            "procedimiento de escalamiento",
            "escalamiento del incidente",
            "escalamiento de incidente",
            "escalar el incidente",
            "escalar a",
            "se escala a",
            "escalado a",
            # Spanish contracts "a el" to "al": "se escala al CISO", "escalar al oficial de seguridad".
            # A plural verb ("se escalan") is not a plural noun, so it needs its own terms.
            "escalar al",
            "se escala al",
            "escalado al",
            "se escalan a",
            "se escalan al",
            "notificar a la alta direccion",
            "notificar a la gerencia",
            "informar a la gerencia",
            "informar a la alta direccion",
            "notificar al regulador",
        ),
        supporting=(
            "management",
            "regulator",
            "contact list",
            "hours",
            "provider",
            "serious",
            "gerencia",
            "alta direccion",
            "regulador",
            "superintendencia",
            "lista de contactos",
            "horas",
            "proveedor",
            "grave",
        ),
        context=_SECURITY_CONTEXT,
    ),
    "RS.MA-05": ControlTerms(
        core=(
            "recovery criteria",
            "criteria for recovery",
            "criteria to start recovery",
            "containment to recovery",
            "end of containment",
            "start recovery",
            "initiate recovery",
            "begin recovery",
            "recovery decision",
            "criterio de recuperacion",
            "criterio para iniciar la recuperacion",
            "iniciar la recuperacion",
            "inicio de la recuperacion",
            "contencion a la recuperacion",
            "fin de la contencion",
            "pasar a la recuperacion",
        ),
        supporting=(
            "containment",
            "eradication",
            "incident response plan",
            "incident manager",
            "contencion",
            "erradicacion",
            "plan de respuesta a incidentes",
            "decision",
            "lider del incidente",
            "comite de crisis",
        ),
        context=_SECURITY_CONTEXT,
    ),
    "RC.RP-02": ControlTerms(
        core=(
            "recovery priority",
            "recovery priorities",
            "restoration order",
            "order of restoration",
            "restored first",
            "recovery time objective",
            "rto",
            "disaster recovery",
            "drp",
            "recovery plan",
            "prioridad de recuperacion",
            "prioridades de recuperacion",
            "orden de restauracion",
            "orden de recuperacion",
            "se restauran primero",
            "tiempo objetivo de recuperacion",
            "recuperacion ante desastres",
            "plan de recuperacion",
        ),
        supporting=(
            "critical systems",
            "business continuity",
            "recovery point objective",
            "exercise",
            "sistemas criticos",
            "continuidad del negocio",
            "plan de continuidad",
            "simulacro",
            "ejercicio",
        ),
        context=_RECOVERY_CONTEXT,
    ),
    "RC.RP-05": ControlTerms(
        core=(
            "restored system",
            "restored data",
            "integrity of restored",
            "verify the restored",
            "return to normal operation",
            "back to normal operation",
            "resume normal operation",
            "normal operation is confirmed",
            "recovery checklist",
            "post recovery verification",
            "sistema restaurado",
            "dato restaurado",
            "verificar los sistemas restaurados",
            "retorno a la operacion normal",
            "regreso a la operacion normal",
            "volver a la operacion normal",
            "restablecer la operacion normal",
            "operacion normal se restablece",
            "lista de verificacion de recuperacion",
            "verificacion posterior a la recuperacion",
        ),
        supporting=(
            "clean",
            "integrity",
            "verify",
            "confirm",
            "malware",
            "limpio",
            "integridad",
            "verificar",
            "confirmar",
            "software malicioso",
        ),
        context=_RECOVERY_CONTEXT,
    ),
}


@dataclass(frozen=True)
class Passage:
    char_start: int  # offsets in the extracted text, end exclusive
    char_end: int
    text: str
    page: int | None
    section: str | None


@dataclass(frozen=True)
class TextMatch:
    control_code: str
    passage: Passage
    excerpt: str
    matched_terms: tuple[str, ...]
    confidence: float


def _fold_char(char: str) -> str:
    lowered = char.lower()
    if not lowered:
        return char
    return unicodedata.normalize("NFKD", lowered)[0]


def fold(text: str) -> str:
    """Lower case without accents, one character for each character, so positions stay valid."""
    return "".join(_fold_char(char) for char in text)


def _term_pattern(term: str) -> re.Pattern[str]:
    # Words may be separated by spaces, hyphens or slashes, and each one may be plural: in Spanish
    # the whole phrase changes ("deshabilitar la cuenta" / "deshabilitar las cuentas").
    words = [re.escape(word) + r"(?:s|es)?" for word in term.split()]
    return re.compile(r"(?<![a-z0-9])" + r"[\s\-/]+".join(words) + r"(?![a-z0-9])")


_PATTERNS = {
    code: (
        tuple((term, _term_pattern(term)) for term in terms.core),
        tuple((term, _term_pattern(term)) for term in terms.supporting),
        tuple(_term_pattern(term) for term in terms.context),
    )
    for code, terms in CONTROL_TERMS.items()
}

# Separator between the cells of a DOCX table row in the extracted text (app/api/v1/endpoints/evidence.py).
TABLE_CELL_SEPARATOR = " | "

_NUMBERED_HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[A-Z]\.|section \d+|article \d+)\s+\S", re.IGNORECASE)


def _is_heading(line: str) -> bool:
    """Numbered lines, lines in capitals and short lines ending with a colon.

    A short line in Title Case is not taken as a heading: it may be a sentence without a final
    period ("MFA Is Required For Admins"), and a heading is never part of a passage's excerpt.
    """
    stripped = line.strip()
    if not 3 <= len(stripped) <= 90 or stripped[-1] in ".;,":
        return False
    # AGRC-273: a DOCX table row ("1 | Revisar accesos", "MFA | SÍ") is content, never a heading.
    if TABLE_CELL_SEPARATOR in stripped:
        return False
    if len(stripped.split()) > 12:
        return False
    if stripped.endswith(":") or _NUMBERED_HEADING.match(stripped):
        return True
    letters = [char for char in stripped if char.isalpha()]
    return len(letters) >= 4 and all(char.isupper() for char in letters)


def split_passages(text: str) -> list[Passage]:
    """Passages of the extracted text, with their offsets, page and section.

    A blank line, a heading, a page break or reaching PASSAGE_TARGET_CHARS ends a passage. Pages
    are known only when the text has page breaks (PDFs uploaded after HU-12); otherwise page is None.
    """
    has_pages = PAGE_BREAK in text
    passages: list[Passage] = []
    page = 1
    section: str | None = None
    start: int | None = None
    end = 0

    def close() -> None:
        nonlocal start
        if start is not None and text[start:end].strip():
            passages.append(
                Passage(
                    char_start=start,
                    char_end=end,
                    text=text[start:end],
                    page=page if has_pages else None,
                    section=section,
                )
            )
        start = None

    position = 0
    for raw_line in re.split(r"(\n|\f)", text):
        if raw_line == "\n":
            position += 1
            continue
        if raw_line == PAGE_BREAK:
            close()
            page += 1
            position += 1
            continue
        line_start, position = position, position + len(raw_line)
        stripped = raw_line.strip()
        if not stripped:
            close()
            continue
        if _is_heading(raw_line):
            close()
            section = stripped.rstrip(":").strip()
            continue
        if start is None:
            start = line_start + (len(raw_line) - len(raw_line.lstrip()))
        end = line_start + len(raw_line.rstrip())
        if end - start >= PASSAGE_TARGET_CHARS:
            close()
    close()
    return passages


def _excerpt(text: str, passage: Passage, first_hit: int) -> str:
    """At most EXCERPT_MAX_CHARS of literal passage text around the first core term."""
    collapsed = " ".join(passage.text.split())
    if len(collapsed) <= EXCERPT_MAX_CHARS:
        return collapsed
    window_start = max(passage.char_start, first_hit - EXCERPT_MAX_CHARS // 3)
    # Start at a word, not in the middle of one.
    while window_start > passage.char_start and not text[window_start - 1].isspace() and window_start < first_hit:
        window_start += 1
    window = " ".join(text[window_start:passage.char_end].split())
    if len(window) <= EXCERPT_MAX_CHARS:
        return window
    cut = window[:EXCERPT_MAX_CHARS]
    last_space = cut.rfind(" ")
    return cut[:last_space] if last_space > EXCERPT_MAX_CHARS // 2 else cut


def _confidence(core_hits: int, supporting_hits: int) -> float:
    score = MIN_MATCH_CONFIDENCE + 0.1 * (core_hits - 1) + 0.1 * min(supporting_hits, 3)
    return round(min(score, MAX_CONFIDENCE), 2)


def match_text(text: str, control_codes: list[str]) -> list[TextMatch]:
    """Matches between the passages of one text and the given controls.

    Controls without terms in CONTROL_TERMS are skipped; the caller reports them. For each control
    the best MAX_MATCHES_PER_FILE_AND_CONTROL passages are kept, most confident first.
    """
    folded = fold(text)
    passages = split_passages(text)
    matches: list[TextMatch] = []
    for code in control_codes:
        if code not in _PATTERNS:
            continue
        core_patterns, supporting_patterns, context_patterns = _PATTERNS[code]
        found = []
        for passage in passages:
            scope = folded[passage.char_start:passage.char_end]
            heading = fold(passage.section or "")
            own_core = []
            heading_core = []
            first_hit = None
            for term, pattern in core_patterns:
                hit = pattern.search(scope)
                if hit:
                    own_core.append(term)
                    if first_hit is None or hit.start() < first_hit:
                        first_hit = hit.start()
                elif pattern.search(heading):
                    heading_core.append(term)
            supporting = [term for term, pattern in supporting_patterns if pattern.search(scope)]
            # The passage must be about the control itself: a core term of its own, or a supporting
            # term under a heading with a core term. A heading never makes a match on its own, so a
            # paragraph with only a date under an "MFA" heading is not shown as MFA evidence.
            if not own_core and not (heading_core and supporting):
                continue
            if context_patterns and not any(
                pattern.search(scope) or pattern.search(heading) for pattern in context_patterns
            ):
                continue
            core = own_core + heading_core
            anchor = passage.char_start + (first_hit or 0)
            found.append(
                TextMatch(
                    control_code=code,
                    passage=passage,
                    excerpt=_excerpt(text, passage, anchor),
                    matched_terms=tuple(core + supporting),
                    confidence=_confidence(len(core), len(supporting)),
                )
            )
        found.sort(key=lambda match: (-match.confidence, match.passage.char_start))
        matches.extend(found[:MAX_MATCHES_PER_FILE_AND_CONTROL])
    return matches


@dataclass(frozen=True)
class PassageMatch:
    evidence_file_id: UUID
    file_name: str
    assessment_control_id: UUID
    control_code: str
    match: TextMatch
    linked: bool  # the file is already linked to this control


@dataclass(frozen=True)
class AssessmentPassageMatches:
    matches: list[PassageMatch]
    files_checked: int
    controls_without_terms: list[str]


def find_passage_matches(
    db: Session,
    organization_id: UUID,
    assessment_id: UUID,
    *,
    evidence_file_id: UUID | None = None,
    min_confidence: float = MIN_MATCH_CONFIDENCE,
) -> AssessmentPassageMatches:
    """Matches for the in-scope controls of one assessment.

    The files are the organization's files of this assessment and the organization's files that
    belong to no assessment: the same files that can be linked to its controls.
    """
    controls = list(
        db.scalars(
            select(AssessmentControl)
            .where(
                AssessmentControl.organization_id == organization_id,
                AssessmentControl.assessment_id == assessment_id,
                AssessmentControl.in_scope.is_(True),
            )
            .order_by(AssessmentControl.control_code)
        )
    )
    statement = select(EvidenceFile).where(
        EvidenceFile.organization_id == organization_id,
        or_(EvidenceFile.assessment_id == assessment_id, EvidenceFile.assessment_id.is_(None)),
    )
    if evidence_file_id is not None:
        statement = statement.where(EvidenceFile.id == evidence_file_id)
    files = list(db.scalars(statement.order_by(EvidenceFile.created_at, EvidenceFile.id)))

    linked_pairs = set(
        db.execute(
            select(EvidenceControlLink.evidence_file_id, EvidenceControlLink.assessment_control_id).where(
                EvidenceControlLink.organization_id == organization_id,
                EvidenceControlLink.assessment_id == assessment_id,
            )
        ).all()
    )
    control_by_code = {control.control_code: control for control in controls}
    codes = list(control_by_code)

    matches = []
    for evidence_file in files:
        for text_match in match_text(evidence_file.extracted_text, codes):
            if text_match.confidence < min_confidence:
                continue
            control = control_by_code[text_match.control_code]
            matches.append(
                PassageMatch(
                    evidence_file_id=evidence_file.id,
                    file_name=evidence_file.original_filename,
                    assessment_control_id=control.id,
                    control_code=control.control_code,
                    match=text_match,
                    linked=(evidence_file.id, control.id) in linked_pairs,
                )
            )
    matches.sort(
        key=lambda item: (item.control_code, -item.match.confidence, item.file_name, item.match.passage.char_start)
    )
    return AssessmentPassageMatches(
        matches=matches,
        files_checked=len(files),
        controls_without_terms=[code for code in codes if code not in CONTROL_TERMS],
    )
