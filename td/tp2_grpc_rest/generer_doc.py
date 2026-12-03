"""TP2 — Génère la documentation des deux API dans doc/.

- doc/openapi.json : contrat OpenAPI 3 de l'API REST (produit par FastAPI) ;
- doc/api-rest.html : page Swagger UI autonome (s'ouvre sans serveur ; « Try it out »
  demande que l'API tourne sur http://localhost:8000) ;
- doc/api-grpc.md : référence du service gRPC, tirée des commentaires de cotisations.proto
  (Swagger ne décrit que les API HTTP ; pour gRPC, le .proto est le contrat).

Lancement : python generer_doc.py
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from google.protobuf import descriptor_pb2
from grpc_tools import protoc

from api_rest import creer_app

ICI = Path(__file__).resolve().parent
DOC = ICI / "doc"
PROTO = "cotisations.proto"

PAGE_SWAGGER = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{titre}</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css">
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.ui = SwaggerUIBundle({{
      spec: {spec},
      dom_id: "#swagger-ui",
      docExpansion: "list",
      defaultModelsExpandDepth: 0
    }});
  </script>
</body>
</html>
"""


# --------------------------------------------------------------------------- REST
def generer_rest() -> dict:
    spec = creer_app().openapi()
    spec["servers"] = [{"url": "http://localhost:8000", "description": "Laboratoire (uvicorn)"}]
    (DOC / "openapi.json").write_text(
        json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    page = PAGE_SWAGGER.format(
        titre=spec["info"]["title"],
        spec=json.dumps(spec, ensure_ascii=False).replace("</", "<\\/"),
    )
    (DOC / "api-rest.html").write_text(page, encoding="utf-8")
    return spec


# --------------------------------------------------------------------------- gRPC
TYPES = {
    descriptor_pb2.FieldDescriptorProto.TYPE_STRING: "string",
    descriptor_pb2.FieldDescriptorProto.TYPE_INT32: "int32",
    descriptor_pb2.FieldDescriptorProto.TYPE_INT64: "int64",
    descriptor_pb2.FieldDescriptorProto.TYPE_BOOL: "bool",
    descriptor_pb2.FieldDescriptorProto.TYPE_DOUBLE: "double",
    descriptor_pb2.FieldDescriptorProto.TYPE_BYTES: "bytes",
}


def lire_descripteur() -> descriptor_pb2.FileDescriptorProto:
    """Compile le .proto en descripteur binaire, en gardant les commentaires."""
    with tempfile.TemporaryDirectory() as tmp:
        sortie = Path(tmp) / "cotisations.pb"
        code = protoc.main([
            "grpc_tools.protoc", f"-I{ICI}", f"--descriptor_set_out={sortie}",
            "--include_source_info", str(ICI / PROTO),
        ])
        if code != 0:
            raise SystemExit(f"protoc a échoué (code {code})")
        jeu = descriptor_pb2.FileDescriptorSet.FromString(sortie.read_bytes())
    return jeu.file[0]


def commentaires(fichier: descriptor_pb2.FileDescriptorProto) -> dict[tuple[int, ...], str]:
    """Associe à chaque élément (chemin du descripteur) son commentaire, avant ou après."""
    resultat = {}
    for loc in fichier.source_code_info.location:
        texte = " ".join(
            ligne.strip() for ligne in (loc.leading_comments + loc.trailing_comments).splitlines()
        ).strip()
        if texte:
            resultat[tuple(loc.path)] = texte
    return resultat


def nom_type(champ: descriptor_pb2.FieldDescriptorProto) -> str:
    return champ.type_name.rsplit(".", 1)[-1] if champ.type_name else TYPES.get(champ.type, "?")


def generer_grpc() -> None:
    f = lire_descripteur()
    com = commentaires(f)
    lignes = [
        "# Référence de l'API gRPC — service des cotisations (TP2)",
        "",
        f"> Générée par `python generer_doc.py` à partir de `{PROTO}` "
        "(paquet `" + f.package + "`). Ne pas modifier à la main.",
        "",
    ]
    for s, service in enumerate(f.service):
        lignes += [f"## Service `{service.name}`", "", com.get((6, s), ""), "",
                   "| Méthode | Requête | Réponse | Type d'appel | Description |",
                   "| --- | --- | --- | --- | --- |"]
        for m, meth in enumerate(service.method):
            genre = "flux serveur" if meth.server_streaming else "unaire"
            reponse = ("stream " if meth.server_streaming else "") + meth.output_type.rsplit(".")[-1]
            lignes.append(
                f"| `{meth.name}` | `{meth.input_type.rsplit('.')[-1]}` | `{reponse}` "
                f"| {genre} | {com.get((6, s, 2, m), '')} |"
            )
        lignes.append("")
    lignes += ["## Messages", ""]
    for i, msg in enumerate(f.message_type):
        lignes += [f"### `{msg.name}`", "", com.get((4, i), ""), "",
                   "| N° | Champ | Type | Description |", "| --- | --- | --- | --- |"]
        for j, champ in enumerate(msg.field):
            lignes.append(
                f"| {champ.number} | `{champ.name}` | `{nom_type(champ)}` "
                f"| {com.get((4, i, 2, j), '')} |"
            )
        lignes.append("")
    lignes += [
        "## Codes d'état",
        "",
        "| Code | Quand | Le client doit… |",
        "| --- | --- | --- |",
        "| `OK` | Succès (y compris une réémission : `doublon = true`) | — |",
        "| `INVALID_ARGUMENT` | Montant ≤ 0, identifiant manquant, ou même identifiant "
        "avec un autre contenu | corriger la requête, **ne pas réessayer** |",
        "| `DEADLINE_EXCEEDED` | Le délai d'attente (2 s) est dépassé | réessayer : "
        "`Enregistrer` est idempotent |",
        "| `UNAVAILABLE` | Serveur injoignable | réessayer plus tard, avec recul |",
        "",
    ]
    texte = "\n".join(lignes)
    while "\n\n\n" in texte:  # éléments sans commentaire
        texte = texte.replace("\n\n\n", "\n\n")
    (DOC / "api-grpc.md").write_text(texte, encoding="utf-8")


def main() -> None:
    DOC.mkdir(exist_ok=True)
    spec = generer_rest()
    generer_grpc()
    print(f"doc/openapi.json   : {len(spec['paths'])} routes (OpenAPI {spec['openapi']})")
    print("doc/api-rest.html  : Swagger UI autonome")
    print("doc/api-grpc.md    : référence du service gRPC")


if __name__ == "__main__":
    main()
