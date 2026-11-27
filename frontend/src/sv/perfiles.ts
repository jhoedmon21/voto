/* Ficha pública de las dos fórmulas del balotaje.
 *
 * Los datos biográficos se mantienen separados del contrato de la API porque
 * son contenido editorial: la hoja de vida que se presentó al JNE y la reseña
 * de prensa regional. Los votos, el avance y los distritos ganados siguen
 * viniendo del cómputo en vivo; aquí no se duplica ningún resultado.
 */

export interface HitoTrayectoria {
  periodo: string;
  cargo: string;
  detalle: string;
}

export interface PerfilCandidato {
  resumen: string;
  edad: number;
  lugarNacimiento: string;
  profesion: string;
  formacion: string[];
  trayectoria: HitoTrayectoria[];
  propuestas: string[];
  vice: {
    nombre: string;
    edad: number;
    profesion: string;
    formacion: string;
    experiencia: string;
  };
  fuente: string;
}

const PERFILES: Record<string, PerfilCandidato> = {
  "FUERZA AREQUIPEÑA": {
    resumen:
      "Médico cirujano y exalcalde provincial de Arequipa (2011–2018). Vuelve a la disputa regional tras dos décadas de gestión municipal.",
    edad: 74,
    lugarNacimiento: "Arequipa, Arequipa",
    profesion: "Médico cirujano",
    formacion: [
      "Medicina, Universidad Nacional de San Agustín (UNSA)",
      "Postgrado en Administración de Servicios, Universidad San Martín de Porres",
      "Postgrado en Educación Ambiental, Universidad Católica de Santa María",
    ],
    trayectoria: [
      {
        periodo: "1998",
        cargo: "Regidor distrital",
        detalle: "Municipalidad de José Luis Bustamante y Rivero.",
      },
      {
        periodo: "2003–2010",
        cargo: "Alcalde distrital",
        detalle: "José Luis Bustamante y Rivero.",
      },
      {
        periodo: "2011–2018",
        cargo: "Alcalde provincial de Arequipa",
        detalle: "Dos periodos consecutivos al frente de la Municipalidad Provincial.",
      },
      {
        periodo: "2018",
        cargo: "Candidato al Gobierno Regional",
        detalle:
          "Renunció a la alcaldía para postular; no resultó elegido en esa elección.",
      },
      {
        periodo: "2026",
        cargo: "Candidato a gobernador regional",
        detalle:
          "Fuerza Arequipeña · primer lugar en la primera vuelta y paso a la segunda.",
      },
    ],
    propuestas: [
      "Fortalecer la atención primaria y la telemedicina en las ocho provincias.",
      "Impulsar Majes II y dos parques agroindustriales en Majes y Camaná.",
      "Serenazgo sin fronteras y casas de refugio en las capitales provinciales.",
      "Descontaminar los ríos Chili y Tambo y ampliar el agua potable rural.",
    ],
    vice: {
      nombre: "Angelina Norma Falconi Herrera",
      edad: 37,
      profesion: "Abogada",
      formacion:
        "Derecho, UCSM · Segunda especialidad en Derecho Notarial y Registral · Magíster en Derecho Constitucional · Doctora en Derecho",
      experiencia:
        "Docente de la Universidad Católica de Santa María y abogada en Estudio Falconi Asociados.",
    },
    fuente:
      "Hoja de vida presentada ante el JNE y reseña de Arequipa Misti Press (10 oct. 2026).",
  },

  "AHORA NACIÓN": {
    resumen:
      "Licenciado en Administración y exalcalde distrital de Majes (2023–2026). Llega al balotaje tras su primera campaña al Gobierno Regional.",
    edad: 32,
    lugarNacimiento: "Juliaca, Puno",
    profesion: "Licenciado en Administración",
    formacion: ["Administración, Universidad Nacional de San Agustín (UNSA)"],
    trayectoria: [
      {
        periodo: "2022",
        cargo: "Regidor distrital",
        detalle: "Municipalidad de Majes, provincia de Caylloma.",
      },
      {
        periodo: "2023–2026",
        cargo: "Alcalde distrital de Majes",
        detalle:
          "Asumió por disposición del JNE y ejerció el cargo hasta abril de 2026.",
      },
      {
        periodo: "2026",
        cargo: "Candidato a gobernador regional",
        detalle:
          "Ahora Nación · segundo lugar en la primera vuelta y paso a la segunda.",
      },
    ],
    propuestas: [
      "Modernizar la infraestructura y el equipamiento de los centros de salud.",
      "Construir una red regional de corredores viales hacia las ocho provincias.",
      "Descentralizar servicios de la UNSA y desarrollar el puerto de Corío.",
      "Crear el complejo regional de seguridad y justicia en Paucarpata.",
    ],
    vice: {
      nombre: "Wendy Gabriela Guillén Meza",
      edad: 43,
      profesion: "Licenciada en Administración de Empresas",
      formacion:
        "Administración de Empresas, UCSM · Postgrado en Gerencia Social, UCSM",
      experiencia: "Experiencia profesional en HSE EIRL.",
    },
    fuente:
      "Hoja de vida presentada ante el JNE y reseña de Arequipa Misti Press (10 oct. 2026).",
  },
};

/** Normaliza el nombre de la organización para tolerar el sufijo `- AN`. */
function claveOrganizacion(organizacion: string): string {
  return organizacion
    .toUpperCase()
    .replace(/\s*[-·]\s*AN$/i, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function perfilDe(organizacion: string): PerfilCandidato | null {
  return PERFILES[claveOrganizacion(organizacion)] ?? null;
}
