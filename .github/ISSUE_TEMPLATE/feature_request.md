name: Feature Request
labels: enhancement
description: Neues Feature oder Verbesserung
title: "feat: "
body:
  - type: textarea
    id: problem
    attributes:
      label: Welches Problem löst das?
    validations:
      required: true
  - type: textarea
    id: solution
    attributes:
      label: Wie stellst du dir die Lösung vor?
    validations:
      required: true
  - type: textarea
    id: alternatives
    attributes:
      label: Alternativen
