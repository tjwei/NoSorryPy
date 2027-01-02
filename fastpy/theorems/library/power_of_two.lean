theorem proof : Statement := by
  intro n r h
  simpa [before, after, Py.pow, Py.shl] using h
