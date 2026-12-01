#!/usr/bin/env node
/**
 * Coletor determinístico de métricas do Frontend (`frontend/src/`) usando a API oficial
 * do compilador `typescript` (sem dependências externas pagas ou binários nativos).
 * Compatível com Windows (PowerShell/CMD) e Linux (GitHub Actions).
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FRONTEND_ROOT = path.resolve(__dirname, "..");
const SRC_ROOT = path.join(FRONTEND_ROOT, "src");

const SUPPORTED_EXTENSIONS = new Set([".ts", ".tsx", ".css"]);

/**
 * Percorre recursivamente `dirPath` retornando caminhos absolutos ordenados.
 * @param {string} dirPath
 * @returns {string[]}
 */
function walkSourceFiles(dirPath) {
  /** @type {string[]} */
  const collected = [];
  if (!fs.existsSync(dirPath)) {
    return collected;
  }

  for (const entry of fs.readdirSync(dirPath, { withFileTypes: true })) {
    if (entry.name === "node_modules" || entry.name === "dist" || entry.name.startsWith(".")) {
      continue;
    }
    const fullPath = path.join(dirPath, entry.name);
    if (entry.isDirectory()) {
      collected.push(...walkSourceFiles(fullPath));
    } else if (entry.isFile()) {
      const ext = path.extname(entry.name).toLowerCase();
      if (SUPPORTED_EXTENSIONS.has(ext)) {
        collected.push(fullPath);
      }
    }
  }
  return collected.sort((a, b) => a.localeCompare(b));
}

/**
 * Conta total de linhas, SLOC, comentários e linhas em branco em arquivos CSS.
 * @param {string} content
 */
function countCssLines(content) {
  const lines = content.length === 0 ? [] : content.split(/\r?\n/);
  let blank = 0;
  let comment = 0;
  let code = 0;
  let inBlockComment = false;

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      if (inBlockComment) {
        comment += 1;
      } else {
        blank += 1;
      }
      continue;
    }

    if (inBlockComment) {
      const endIdx = trimmed.indexOf("*/");
      if (endIdx === -1) {
        comment += 1;
      } else {
        inBlockComment = false;
        const after = trimmed.slice(endIdx + 2).trim();
        if (after && !after.startsWith("/*")) {
          code += 1;
        } else if (after.startsWith("/*") && !after.includes("*/")) {
          inBlockComment = true;
          comment += 1;
        } else {
          comment += 1;
        }
      }
      continue;
    }

    if (trimmed.startsWith("/*")) {
      const endIdx = trimmed.indexOf("*/", 2);
      if (endIdx === -1) {
        inBlockComment = true;
        comment += 1;
      } else {
        const after = trimmed.slice(endIdx + 2).trim();
        if (after) {
          code += 1;
        } else {
          comment += 1;
        }
      }
    } else {
      code += 1;
    }
  }

  return {
    total_lines: lines.length,
    code_lines: code,
    comment_lines: comment,
    blank_lines: blank,
  };
}

/**
 * Conta linhas de código, comentários e linhas em branco usando `ts.createScanner`
 * e o mapa de linhas de `ts.SourceFile`.
 * @param {string} content
 * @param {ts.SourceFile} sourceFile
 * @param {ts.ScriptKind} scriptKind
 */
function countTsLines(content, sourceFile, scriptKind) {
  const lines = content.length === 0 ? [] : content.split(/\r?\n/);
  const totalLines = lines.length;
  /** @type {Set<number>} */
  const codeLineSet = new Set();
  /** @type {Set<number>} */
  const commentLineSet = new Set();

  const scanner = ts.createScanner(
    ts.ScriptTarget.Latest,
    /* skipTrivia */ false,
    scriptKind === ts.ScriptKind.TSX ? ts.LanguageVariant.JSX : ts.LanguageVariant.Standard,
    content
  );

  let token = scanner.scan();
  while (token !== ts.SyntaxKind.EndOfFileToken) {
    const startPos = scanner.getTokenPos();
    const endPos = scanner.getTextPos();

    if (
      token === ts.SyntaxKind.SingleLineCommentTrivia ||
      token === ts.SyntaxKind.MultiLineCommentTrivia
    ) {
      const startLine = sourceFile.getLineAndCharacterOfPosition(startPos).line;
      const endLine = sourceFile.getLineAndCharacterOfPosition(Math.max(startPos, endPos - 1)).line;
      for (let ln = startLine; ln <= endLine; ln += 1) {
        commentLineSet.add(ln);
      }
    } else if (
      token !== ts.SyntaxKind.WhitespaceTrivia &&
      token !== ts.SyntaxKind.NewLineTrivia
    ) {
      const startLine = sourceFile.getLineAndCharacterOfPosition(startPos).line;
      const endLine = sourceFile.getLineAndCharacterOfPosition(Math.max(startPos, endPos - 1)).line;
      for (let ln = startLine; ln <= endLine; ln += 1) {
        codeLineSet.add(ln);
      }
    }
    token = scanner.scan();
  }

  let blank = 0;
  let code = 0;
  let comment = 0;

  for (let i = 0; i < totalLines; i += 1) {
    if (lines[i].trim().length === 0) {
      if (commentLineSet.has(i) && !codeLineSet.has(i)) {
        comment += 1;
      } else {
        blank += 1;
      }
    } else if (codeLineSet.has(i)) {
      code += 1;
    } else if (commentLineSet.has(i)) {
      comment += 1;
    } else {
      code += 1;
    }
  }

  return {
    total_lines: totalLines,
    code_lines: code,
    comment_lines: comment,
    blank_lines: blank,
  };
}

/**
 * Analisa nós AST de um `SourceFile` TypeScript/TSX.
 * @param {ts.SourceFile} sourceFile
 */
function analyzeTsAst(sourceFile) {
  let functionDeclarations = 0;
  let arrowFunctions = 0;
  let functionExpressions = 0;
  let methodDeclarations = 0;
  let interfaces = 0;
  let typeAliases = 0;
  let reactComponents = 0;

  /**
   * Verifica se o nó contém JSX em sua subárvore imediata de retorno.
   * @param {ts.Node} rootNode
   */
  function containsJsx(rootNode) {
    let found = false;
    function walkJsx(n) {
      if (found) return;
      if (
        ts.isJsxElement(n) ||
        ts.isJsxSelfClosingElement(n) ||
        ts.isJsxFragment(n)
      ) {
        found = true;
        return;
      }
      ts.forEachChild(n, walkJsx);
    }
    ts.forEachChild(rootNode, walkJsx);
    return found;
  }

  /**
   * @param {ts.Node} node
   */
  function visit(node) {
    if (ts.isFunctionDeclaration(node)) {
      functionDeclarations += 1;
      const fnName = node.name?.text || "";
      if (/^[A-Z]/.test(fnName) && containsJsx(node)) {
        reactComponents += 1;
      }
    } else if (ts.isArrowFunction(node)) {
      arrowFunctions += 1;
      if (
        ts.isVariableDeclaration(node.parent) &&
        ts.isIdentifier(node.parent.name) &&
        /^[A-Z]/.test(node.parent.name.text) &&
        containsJsx(node)
      ) {
        reactComponents += 1;
      } else if (
        ts.isCallExpression(node.parent) &&
        ts.isVariableDeclaration(node.parent.parent) &&
        ts.isIdentifier(node.parent.parent.name) &&
        /^[A-Z]/.test(node.parent.parent.name.text) &&
        containsJsx(node)
      ) {
        // Ex.: React.forwardRef(...)
        reactComponents += 1;
      }
    } else if (ts.isFunctionExpression(node)) {
      functionExpressions += 1;
    } else if (ts.isMethodDeclaration(node)) {
      methodDeclarations += 1;
    } else if (ts.isInterfaceDeclaration(node)) {
      interfaces += 1;
    } else if (ts.isTypeAliasDeclaration(node)) {
      typeAliases += 1;
    }

    ts.forEachChild(node, visit);
  }

  visit(sourceFile);

  return {
    function_declarations: functionDeclarations,
    arrow_functions: arrowFunctions,
    function_expressions: functionExpressions,
    method_declarations: methodDeclarations,
    total_functions_and_components:
      functionDeclarations +
      arrowFunctions +
      functionExpressions +
      methodDeclarations,
    react_components: reactComponents,
    interfaces,
    type_aliases: typeAliases,
    total_interfaces_and_types: interfaces + typeAliases,
  };
}

function collectFrontendMetrics() {
  const files = walkSourceFiles(SRC_ROOT);

  const byExtension = {
    ".ts": { files: 0, total_lines: 0, code_lines: 0, comment_lines: 0, blank_lines: 0 },
    ".tsx": { files: 0, total_lines: 0, code_lines: 0, comment_lines: 0, blank_lines: 0 },
    ".css": { files: 0, total_lines: 0, code_lines: 0, comment_lines: 0, blank_lines: 0 },
  };

  let totalLines = 0;
  let codeLines = 0;
  let commentLines = 0;
  let blankLines = 0;

  let functionDeclarations = 0;
  let arrowFunctions = 0;
  let functionExpressions = 0;
  let methodDeclarations = 0;
  let reactComponents = 0;
  let interfaces = 0;
  let typeAliases = 0;

  /** @type {string[]} */
  const featurePages = [];

  for (const fullPath of files) {
    const ext = path.extname(fullPath).toLowerCase();
    const relPosix = path.relative(FRONTEND_ROOT, fullPath).split(path.sep).join("/");
    const content = fs.readFileSync(fullPath, "utf8");

    if (relPosix.startsWith("src/features/") && relPosix.endsWith("Page.tsx")) {
      featurePages.push(relPosix);
    }

    let lineStats;
    if (ext === ".css") {
      lineStats = countCssLines(content);
    } else {
      const scriptKind = ext === ".tsx" ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
      const sourceFile = ts.createSourceFile(
        relPosix,
        content,
        ts.ScriptTarget.Latest,
        /* setParentNodes */ true,
        scriptKind
      );
      lineStats = countTsLines(content, sourceFile, scriptKind);
      const astStats = analyzeTsAst(sourceFile);

      functionDeclarations += astStats.function_declarations;
      arrowFunctions += astStats.arrow_functions;
      functionExpressions += astStats.function_expressions;
      methodDeclarations += astStats.method_declarations;
      reactComponents += astStats.react_components;
      interfaces += astStats.interfaces;
      typeAliases += astStats.type_aliases;
    }

    byExtension[ext].files += 1;
    byExtension[ext].total_lines += lineStats.total_lines;
    byExtension[ext].code_lines += lineStats.code_lines;
    byExtension[ext].comment_lines += lineStats.comment_lines;
    byExtension[ext].blank_lines += lineStats.blank_lines;

    totalLines += lineStats.total_lines;
    codeLines += lineStats.code_lines;
    commentLines += lineStats.comment_lines;
    blankLines += lineStats.blank_lines;
  }

  return {
    total_files: files.length,
    total_lines: totalLines,
    code_lines: codeLines,
    comment_lines: commentLines,
    blank_lines: blankLines,
    by_extension: byExtension,
    ast: {
      function_declarations: functionDeclarations,
      arrow_functions: arrowFunctions,
      function_expressions: functionExpressions,
      method_declarations: methodDeclarations,
      total_functions_and_components:
        functionDeclarations +
        arrowFunctions +
        functionExpressions +
        methodDeclarations,
      react_components: reactComponents,
      interfaces,
      type_aliases: typeAliases,
      total_interfaces_and_types: interfaces + typeAliases,
    },
    feature_pages_count: featurePages.length,
    feature_pages: featurePages,
  };
}

const metrics = collectFrontendMetrics();
process.stdout.write(`${JSON.stringify(metrics, null, 2)}\n`);
