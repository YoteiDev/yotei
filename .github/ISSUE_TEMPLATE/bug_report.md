name: Bug Report
labels: bug
description: Etwas funktioniert nicht wie erwartet
title: "bug: "
body:
  - type: textarea
    id: what
    attributes:
      label: Was ist passiert?
      description: Tatsächliches Verhalten
    validations:
      required: true
  - type: textarea
    id: expected
    attributes:
      label: Was hättest du erwartet?
    validations:
      required: true
  - type: textarea
    id: steps
    attributes:
      label: Schritte zur Reproduktion
      placeholder: |
        1.
        2.
        3.
    validations:
      required: true
  - type: input
    id: version
    attributes:
      label: App-Version / Tag
      placeholder: z. B. v0.2.0-dev.8
  - type: textarea
    id: context
    attributes:
      label: Umgebung / Screenshots / Logs
