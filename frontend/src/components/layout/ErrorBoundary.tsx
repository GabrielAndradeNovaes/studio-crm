import * as React from "react";
import { AlertOctagon, RotateCcw } from "lucide-react";
import { Button, Card } from "@/components/ui/primitives";

interface ErrorBoundaryState {
  hasError: boolean;
  errorMessage: string | null;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, errorMessage: null };
  }

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return {
      hasError: true,
      errorMessage:
        error instanceof Error ? error.message : "Erro inesperado na aplicação.",
    };
  }

  componentDidCatch(error: unknown, info: React.ErrorInfo): void {
    console.error("[ErrorBoundary]", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="flex min-h-screen items-center justify-center bg-slate-50 p-4">
          <Card className="max-w-md space-y-4 p-6 text-center">
            <div className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-full bg-red-100 text-red-700">
              <AlertOctagon className="h-6 w-6" aria-hidden="true" />
            </div>
            <div className="space-y-1">
              <h1 className="text-lg font-bold text-slate-900">
                Algo saiu do esperado nesta tela
              </h1>
              <p className="text-sm text-muted-foreground">
                Seus dados no servidor permanecem protegidos. Recarregue a página
                para retomar a operação com segurança.
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-2 pt-2">
              <Button
                variant="outline"
                onClick={() => {
                  this.setState({ hasError: false, errorMessage: null });
                  window.location.assign("/");
                }}
              >
                Ir para o Início
              </Button>
              <Button onClick={() => window.location.reload()}>
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
                Recarregar sistema
              </Button>
            </div>
          </Card>
        </main>
      );
    }

    return this.props.children;
  }
}
