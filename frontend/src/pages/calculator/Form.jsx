import { sections } from './fields'

const box = (error) =>
  // The scroll margin keeps a focused input clear of the sticky result.
  `h-11 w-full min-w-0 scroll-mt-44 rounded-md border bg-page px-3 ${error ? 'border-bad' : 'border-control'}`

const problem = (error) => error && (error.missing ? 'Needed for the result.' : error.message)

function Note({ id, error, hint }) {
  if (error) {
    return (
      <p id={id} className="mt-1 text-sm text-bad">
        {error}
      </p>
    )
  }
  return hint ? (
    <p id={id} className="mt-1 text-sm text-muted">
      {hint}
    </p>
  ) : null
}

function Input({ field, value, onChange, error, ...rest }) {
  const props = {
    id: field.name,
    name: field.name,
    value,
    onChange: (event) => onChange(field.name, event.target.value),
    'aria-invalid': !!error,
    'aria-describedby': error || field.hint ? `${field.describedBy ?? field.name}-note` : undefined,
    className: box(error),
    ...rest,
  }
  if (field.kind === 'date') return <input type="date" {...props} />
  if (field.kind === 'select') {
    return (
      <select {...props}>
        <option value="">Choose</option>
        {field.options.map((option) => (
          <option key={option} value={option}>
            {option}%
          </option>
        ))}
      </select>
    )
  }
  return <input type="text" inputMode="decimal" autoComplete="off" {...props} />
}

function Field({ field, values, errors, onChange }) {
  const error = problem(errors[field.name])
  return (
    <div className={field.wide ? 'col-span-full' : ''}>
      <label htmlFor={field.name} className="mb-1 block text-sm font-semibold">
        {field.label}
        {field.optional && <span className="font-normal text-muted"> (optional)</span>}
      </label>
      <Input field={field} value={values[field.name]} onChange={onChange} error={error} />
      <Note id={`${field.name}-note`} error={error} hint={field.hint} />
    </div>
  )
}

function Ratio({ field, values, errors, onChange }) {
  const error = problem(errors[field.buys.name] ?? errors[field.per.name])
  const input = (part) => (
    <Input
      field={{ ...part, describedBy: field.buys.name }}
      value={values[part.name]}
      onChange={onChange}
      error={problem(errors[part.name])}
      aria-label={part.label}
    />
  )
  return (
    <div className="col-span-full">
      <p className="mb-1 text-sm font-semibold">{field.label}</p>
      <div className="grid grid-cols-[1fr_auto_1fr_auto] items-center gap-2">
        {input(field.buys)}
        <span className="text-sm">for every</span>
        {input(field.per)}
        <span className="text-sm">held</span>
      </div>
      <Note id={`${field.buys.name}-note`} error={error} />
    </div>
  )
}

export function Form(props) {
  return (
    <form onSubmit={(event) => event.preventDefault()} className="space-y-8">
      {sections.map((section) => (
        <fieldset key={section.title} className="min-w-0">
          <legend className="text-lg font-bold">{section.title}</legend>
          {section.note && <p className="mt-1 text-sm text-muted">{section.note}</p>}
          <div className="mt-3 grid grid-cols-2 items-start gap-x-4 gap-y-4">
            {section.fields.map((field) =>
              field.kind === 'ratio' ? (
                <Ratio key={field.label} field={field} {...props} />
              ) : (
                <Field key={field.name} field={field} {...props} />
              ),
            )}
          </div>
        </fieldset>
      ))}
    </form>
  )
}
