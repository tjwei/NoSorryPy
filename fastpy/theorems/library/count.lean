theorem count_loop {T : Type} (xs : List T) (n : Int) :
    (forIn xs n fun _ (s : Int) => (pure (ForInStep.yield (s + 1)) : Option _)) = some (n + xs.length) := by
  induction xs generalizing n with
  | nil => simp
  | cons x xs ih => simp only [List.forIn_cons, pure_bind, ih, List.length_cons]; congr 1; omega

theorem proof : Statement := by
  intro T _ xs r h
  simp only [after, count_loop] at h
  simpa [before, Py.len] using h
