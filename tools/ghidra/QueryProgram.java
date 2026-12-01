// One-shot read-only static query. Headless must pass -noanalysis -readOnly.
// Ghidra is the reverse-engineering database; this script answers one operation
// per invocation and reports only what the imported program contains.
//@category EU4.RE
import com.google.gson.*;
import ghidra.app.decompiler.*;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.pcode.*;
import ghidra.program.model.symbol.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class QueryProgram extends GhidraScript {

    private long imageBase;
    private AddressSpace space;

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 2) {
            throw new IllegalArgumentException(
                    "usage: QueryProgram.java <request.json> <response.json>");
        }
        JsonObject request = JsonParser.parseString(
                Files.readString(Path.of(args[0]))).getAsJsonObject();
        imageBase = currentProgram.getImageBase().getOffset();
        space = currentProgram.getAddressFactory().getDefaultAddressSpace();
        JsonObject out = identity();
        try {
            switch (request.get("op").getAsString()) {
                case "resolve" -> resolveOp(request, out);
                case "function" -> functionOp(request, out);
                case "decompile" -> decompileOp(request, out);
                case "disassemble" -> disassembleOp(request, out);
                case "callers" -> edgesOp(request, out, false);
                case "callees" -> edgesOp(request, out, true);
                case "address" -> addressOp(request, out);
                case "xrefs" -> xrefsOp(request, out);
                case "pcode" -> pcodeOp(request, out);
                default -> unavailable(out, "unsupported operation");
            }
            if (!out.has("status")) {
                unavailable(out, "operation produced no result");
            }
        } catch (Exception exception) {
            unavailable(out, message(exception));
        }
        Files.writeString(Path.of(args[1]), out.toString(), StandardCharsets.UTF_8);
    }

    private JsonObject identity() {
        return obj("program_name", currentProgram.getName(),
                "image_base", imageBase,
                "executable_sha256", currentProgram.getExecutableSHA256());
    }

    private void resolveOp(JsonObject request, JsonObject out) {
        List<Function> matches = resolve(request);
        matchesOut(out, matches.isEmpty() ? "absent"
                : matches.size() > 1 ? "ambiguous" : "present", request, matches);
    }

    private void functionOp(JsonObject request, JsonObject out) {
        Function function = singleFunction(request, out);
        if (function == null) return;
        JsonArray body = new JsonArray();
        for (AddressRange range : function.getBody()) {
            body.add(obj("start_rva", rva(range.getMinAddress()),
                    "end_rva", rva(next(range.getMaxAddress()))));
        }
        JsonObject result = obj("entry_rva", rva(function.getEntryPoint()),
                "name", function.getName(), "thunk", function.isThunk(),
                "no_body", function.getBody().isEmpty());
        result.add("body", body);
        hypothesis(function, result);
        out.addProperty("status", "present");
        out.add("result", result);
    }

    private void decompileOp(JsonObject request, JsonObject out) {
        Function function = singleFunction(request, out);
        if (function == null) return;
        String text = "";
        DecompInterface decompiler = new DecompInterface();
        try {
            if (!decompiler.openProgram(currentProgram)) {
                unavailable(out, "decompiler could not open the program");
                return;
            }
            DecompileResults results = decompiler.decompileFunction(
                    function, decompileTimeout(request), monitor);
            if (results != null && results.decompileCompleted()
                    && results.getDecompiledFunction() != null) {
                text = results.getDecompiledFunction().getC();
                text = text == null ? "" : text;
            } else if (results != null && results.isTimedOut()) {
                out.addProperty("status", "timeout");
                out.addProperty("detail", "decompiler timed out");
                writeDecompile(out, function, "failed", "");
                return;
            } else {
                String error = results == null || results.getErrorMessage() == null
                        || results.getErrorMessage().isBlank()
                        ? "decompilation failed" : results.getErrorMessage();
                unavailable(out, error);
                writeDecompile(out, function, "failed", "");
                return;
            }
        } finally {
            decompiler.dispose();
        }
        int total = text.length();
        int start = Math.min(Math.max(offset(request), 0), total);
        int end = Math.min(total, start + limit(request));
        out.addProperty("status", "present");
        out.addProperty("total", total);
        out.addProperty("returned", end - start);
        writeDecompile(out, function, "success", text.substring(start, end));
    }

    private void writeDecompile(JsonObject out, Function function, String status,
                                String text) {
        JsonObject result = obj("entry_rva", rva(function.getEntryPoint()),
                "name", function.getName(), "decompile_status", status,
                "pseudocode", text);
        out.add("result", result);
    }

    private void disassembleOp(JsonObject request, JsonObject out) {
        Function function = singleFunction(request, out);
        if (function == null) return;
        List<JsonObject> rows = new ArrayList<>();
        for (Instruction instruction : currentProgram.getListing()
                .getInstructions(function.getBody(), true)) {
            rows.add(instructionRow(instruction));
        }
        JsonObject result = obj("entry_rva", rva(function.getEntryPoint()),
                "name", function.getName());
        result.add("instructions", page(out, request, rows, row -> row));
        out.addProperty("status", "present");
        out.add("result", result);
    }

    private void edgesOp(JsonObject request, JsonObject out, boolean called) {
        Function function = singleFunction(request, out);
        if (function == null) return;
        List<Function> rows = new ArrayList<>(called
                ? function.getCalledFunctions(monitor)
                : function.getCallingFunctions(monitor));
        rows.sort(Comparator
                .comparingLong((Function edge) -> edge.getEntryPoint().getOffset())
                .thenComparing((Function edge) -> edge.getName()));
        JsonObject result = obj("entry_rva", rva(function.getEntryPoint()),
                "name", function.getName());
        result.add("functions", page(out, request, rows, this::edgeRow));
        out.addProperty("status", "present");
        out.add("result", result);
    }

    private void addressOp(JsonObject request, JsonObject out) {
        Address address = addressOf(query(request));
        if (address == null) { unavailable(out, "invalid address"); return; }
        MemoryBlock block = currentProgram.getMemory().getBlock(address);
        if (block == null) { out.addProperty("status", "unmapped"); return; }
        Listing listing = currentProgram.getListing();
        Instruction instruction = listing.getInstructionAt(address);
        Instruction containing = instruction == null
                ? listing.getInstructionContaining(address) : null;
        Data defined = definedData(listing, address);
        JsonObject result = obj("rva", rva(address), "block", block.getName(),
                "initialized", block.isInitialized(),
                "defined", instruction != null || containing != null
                        || defined != null);
        if (instruction != null) {
            result.addProperty("defined_kind", "instruction");
        } else if (containing != null) {
            result.addProperty("defined_kind", "instruction");
            result.addProperty("instruction_start_rva", rva(containing.getAddress()));
        } else if (defined != null) {
            result.addProperty("defined_kind", "data");
            if (!defined.getAddress().equals(address)) {
                result.addProperty("defined_at_rva", rva(defined.getAddress()));
            }
        } else {
            result.addProperty("defined_kind", "undefined");
        }
        if (defined != null && defined.getDataType() != null) {
            result.addProperty("data_type", defined.getDataType().getDisplayName());
        }
        Symbol symbol = currentProgram.getSymbolTable().getPrimarySymbol(address);
        if (symbol != null) {
            result.addProperty("symbol", symbol.getName());
        }
        if (!block.isInitialized()) {
            result.addProperty("value_kind", "uninitialized");
        } else {
            String bytes = readBytes(address, block);
            result.addProperty("value_kind", bytes == null
                    ? "unreadable" : "static_image");
            result.addProperty("static_bytes", bytes);
        }
        out.addProperty("status", "present");
        out.add("result", result);
    }

    private void xrefsOp(JsonObject request, JsonObject out) {
        Address address = addressOf(query(request));
        if (address == null) { unavailable(out, "invalid address"); return; }
        if (currentProgram.getMemory().getBlock(address) == null) {
            out.addProperty("status", "unmapped"); return;
        }
        List<JsonObject> rows = new ArrayList<>();
        ReferenceIterator references = currentProgram.getReferenceManager()
                .getReferencesTo(address);
        while (references.hasNext()) {
            rows.add(referenceRow(references.next(), address));
        }
        rows.sort(Comparator.comparing(QueryProgram::fromKey)
                .thenComparing(row -> row.get("type").getAsString()));
        JsonObject result = obj("rva", rva(address));
        result.add("references", page(out, request, rows, row -> row));
        out.addProperty("status", "present");
        out.add("result", result);
    }

    private void pcodeOp(JsonObject request, JsonObject out) {
        Address address = addressOf(query(request));
        if (address == null) { unavailable(out, "invalid address"); return; }
        if (currentProgram.getMemory().getBlock(address) == null) {
            out.addProperty("status", "unmapped"); return;
        }
        Instruction instruction = currentProgram.getListing()
                .getInstructionAt(address);
        if (instruction == null) {
            unavailable(out, "no instruction starts at the requested address");
            return;
        }
        JsonObject result = obj("rva", rva(address),
                "mnemonic", instruction.getMnemonicString(),
                "text", instruction.toString());
        result.add("pcode", page(out, request, pcodeRows(instruction), row -> row));
        out.addProperty("status", "present");
        out.add("result", result);
    }

    private Function singleFunction(JsonObject request, JsonObject out) {
        List<Function> matches = resolve(request);
        if (matches.isEmpty() || matches.size() > 1) {
            matchesOut(out, matches.isEmpty() ? "absent" : "ambiguous",
                    request, matches);
            return null;
        }
        return matches.get(0);
    }

    private List<Function> resolve(JsonObject request) {
        JsonObject query = request.getAsJsonObject("query");
        String value = query.get("value").getAsString();
        List<Function> matches = new ArrayList<>();
        if (!"name".equals(query.get("kind").getAsString())) {
            Address entry = addressOf(value);
            Function candidate = entry == null ? null
                    : currentProgram.getFunctionManager().getFunctionAt(entry);
            if (candidate != null) {
                matches.add(candidate);
            }
            return matches;
        }
        String base = value;
        int split = value.lastIndexOf("::");
        if (split >= 0 && split + 2 < value.length()) {
            base = value.substring(split + 2);
        }
        Map<Long, Function> found = new LinkedHashMap<>();
        SymbolIterator symbols = currentProgram.getSymbolTable().getSymbols(base);
        while (symbols.hasNext()) {
            Symbol symbol = symbols.next();
            if (symbol.getSymbolType() != SymbolType.FUNCTION
                    || !(symbol.getObject() instanceof Function candidate)
                    || candidate.isExternal()) {
                continue;
            }
            if (!value.equals(symbol.getName())
                    && !value.equals(symbol.getName(true))) {
                continue;
            }
            found.putIfAbsent(candidate.getEntryPoint().getOffset(), candidate);
        }
        matches.addAll(found.values());
        matches.sort(Comparator.comparingLong(
                function -> function.getEntryPoint().getOffset()));
        return matches;
    }

    private void matchesOut(JsonObject out, String status, JsonObject request,
                            List<Function> matches) {
        JsonObject result = new JsonObject();
        result.add("matches", page(out, request, matches, this::matchRow));
        out.addProperty("status", status);
        out.add("result", result);
    }

    private JsonObject instructionRow(Instruction instruction) {
        String bytes = null;
        try {
            bytes = hex(instruction.getBytes());
        } catch (MemoryAccessException exception) {
            bytes = null;
        }
        JsonObject row = obj("rva", rva(instruction.getAddress()),
                "bytes", bytes, "mnemonic", instruction.getMnemonicString(),
                "text", instruction.toString());
        row.add("references", referencesFrom(instruction));
        return row;
    }

    private JsonArray referencesFrom(Instruction instruction) {
        JsonArray rows = new JsonArray();
        Reference[] references = instruction.getReferencesFrom();
        if (references == null) {
            return rows;
        }
        for (Reference reference : references) {
            if (reference == null) {
                continue;
            }
            Address to = reference.getToAddress();
            String target = rva(to);
            rows.add(obj("type", reference.getReferenceType().getName(),
                    target != null ? "target_rva" : "target_external",
                    target != null ? target : to == null ? null : to.toString()));
        }
        return rows;
    }

    private JsonObject referenceRow(Reference reference, Address target) {
        RefType type = reference.getReferenceType();
        Address from = reference.getFromAddress();
        String fromRva = rva(from);
        Function caller = currentProgram.getFunctionManager()
                .getFunctionContaining(from);
        boolean unresolved = type.isCall() || type.isComputed() || type.isIndirect()
                ? currentProgram.getFunctionManager()
                        .getFunctionContaining(target) == null
                : type.isData() && definedData(currentProgram.getListing(),
                        target) == null;
        JsonObject row = obj("kind", type.isData() ? "data" : "code",
                "type", type.getName(),
                fromRva != null ? "from_rva" : "from_external",
                fromRva != null ? fromRva : from.toString(),
                "unresolved", unresolved);
        if (caller != null && !caller.isExternal()) {
            row.addProperty("from_function_rva", rva(caller.getEntryPoint()));
            row.addProperty("from_function", caller.getName());
        }
        return row;
    }

    private JsonObject edgeRow(Function function) {
        JsonObject row = obj("name", function.getName(),
                "external", function.isExternal());
        if (!function.isExternal()) row.addProperty("entry_rva", rva(function.getEntryPoint()));
        return row;
    }

    private JsonObject matchRow(Function function) {
        return obj("entry_rva", rva(function.getEntryPoint()),
                "name", function.getName());
    }

    private List<JsonObject> pcodeRows(Instruction instruction) {
        List<JsonObject> rows = new ArrayList<>();
        PcodeOp[] operations = instruction.getPcode();
        if (operations == null) {
            return rows;
        }
        for (PcodeOp operation : operations) {
            JsonObject row = obj("mnemonic", operation.getMnemonic());
            if (operation.getOutput() != null) {
                row.add("output", varnode(operation.getOutput()));
            }
            JsonArray inputs = new JsonArray();
            for (Varnode input : operation.getInputs()) {
                inputs.add(varnode(input));
            }
            row.add("inputs", inputs);
            rows.add(row);
        }
        return rows;
    }

    private JsonObject varnode(Varnode node) {
        Address address = node.getAddress();
        JsonObject row = obj("space", address.getAddressSpace().getName(),
                "offset", address.getOffset(), "size", node.getSize());
        String asRva = rva(address);
        if (node.isAddress() && asRva != null) {
            row.addProperty("rva", asRva);
        }
        return row;
    }

    private void hypothesis(Function function, JsonObject result) {
        JsonArray parameters = new JsonArray();
        for (Parameter parameter : function.getParameters()) {
            parameters.add(obj("name", parameter.getName(),
                    "type", parameter.getDataType() == null ? null
                            : parameter.getDataType().getDisplayName()));
        }
        result.add("hypothesis", obj("source", "ghidra",
                "calling_convention", function.getCallingConventionName(),
                "return_type", function.getReturnType() == null ? null
                        : function.getReturnType().getDisplayName(),
                "parameters", parameters));
    }

    private Address addressOf(String text) {
        try {
            long rva = Long.parseUnsignedLong(text.startsWith("0x")
                    || text.startsWith("0X") ? text.substring(2) : text, 16);
            return space.getAddress(Math.addExact(imageBase, rva));
        } catch (RuntimeException exception) {
            return null;
        }
    }

    private String rva(Address address) {
        if (address == null || !address.isMemoryAddress()
                || !address.getAddressSpace().equals(space)) {
            return null;
        }
        long offset = address.getOffset() - imageBase;
        return offset < 0 ? null : String.format("0x%x", offset);
    }

    private Address next(Address address) {
        try {
            return address.add(1);
        } catch (AddressOutOfBoundsException exception) {
            return address;
        }
    }

    private Data definedData(Listing listing, Address address) {
        Data at = listing.getDefinedDataAt(address);
        if (at != null) {
            return at;
        }
        Data containing = listing.getDataContaining(address);
        return containing == null ? null
                : listing.getDefinedDataAt(containing.getAddress());
    }

    private String readBytes(Address address, MemoryBlock block) {
        int count = (int) Math.min(16,
                Math.max(block.getEnd().subtract(address) + 1, 0));
        if (count == 0) {
            return null;
        }
        byte[] buffer = new byte[count];
        try {
            currentProgram.getMemory().getBytes(address, buffer);
        } catch (MemoryAccessException exception) {
            return null;
        }
        return hex(buffer);
    }

    private static String hex(byte[] raw) {
        if (raw == null) {
            return null;
        }
        StringBuilder builder = new StringBuilder(raw.length * 2);
        for (byte value : raw) {
            builder.append(String.format("%02x", value & 0xff));
        }
        return builder.toString();
    }

    private static String fromKey(JsonObject row) {
        return row.has("from_rva")
                ? String.format("%016x", Long.parseLong(
                        row.get("from_rva").getAsString().substring(2), 16))
                : row.get("from_external").getAsString();
    }

    private interface Row<T> {
        JsonObject of(T value);
    }

    private <T> JsonArray page(JsonObject out, JsonObject request, List<T> rows,
                               Row<T> mapper) {
        int start = offset(request);
        List<T> page = start >= rows.size() ? List.of()
                : rows.subList(start, Math.min(rows.size(), start + limit(request)));
        out.addProperty("total", rows.size());
        out.addProperty("returned", page.size());
        JsonArray array = new JsonArray();
        for (T row : page) {
            array.add(mapper.of(row));
        }
        return array;
    }

    private static JsonObject obj(Object... pairs) {
        JsonObject out = new JsonObject();
        for (int index = 0; index < pairs.length; index += 2) {
            String key = (String) pairs[index];
            Object value = pairs[index + 1];
            if (value == null) {
                out.add(key, JsonNull.INSTANCE);
            } else if (value instanceof JsonElement element) {
                out.add(key, element);
            } else if (value instanceof Number number) {
                out.addProperty(key, number);
            } else if (value instanceof Boolean bool) {
                out.addProperty(key, bool);
            } else {
                out.addProperty(key, value.toString());
            }
        }
        return out;
    }

    private static String query(JsonObject request) {
        return request.getAsJsonObject("query").get("value").getAsString();
    }

    private static int number(JsonObject request, String key, int fallback) {
        return request.has(key) ? request.get(key).getAsInt() : fallback;
    }

    private static int offset(JsonObject request) {
        return number(request, "offset", 0);
    }

    private static int limit(JsonObject request) {
        return number(request, "limit", 100);
    }

    private static int decompileTimeout(JsonObject request) {
        return number(request, "decompile_timeout", 60);
    }

    private static void unavailable(JsonObject out, String detail) {
        out.addProperty("status", "unavailable");
        out.addProperty("detail", detail);
    }

    private static String message(Exception exception) {
        return exception.getMessage() == null
                ? exception.getClass().getSimpleName() : exception.getMessage();
    }
}
