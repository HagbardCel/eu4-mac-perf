// One-shot read-only static query. Headless must pass -noanalysis -readOnly.
// Ghidra is the reverse-engineering database; this script answers one operation
// per invocation and reports only what the imported program contains.
//@category EU4.RE
import com.google.gson.*;
import ghidra.app.decompiler.*;
import ghidra.app.script.GhidraScript;
import ghidra.framework.Application;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.pcode.*;
import ghidra.program.model.symbol.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class QueryProgram extends GhidraScript {

    private static final Set<String> FUNCTION_OPS = Set.of(
            "function", "decompile", "disassemble", "callers", "callees");
    private static final Set<String> ADDRESS_OPS = Set.of("address", "xrefs", "pcode");

    private long imageBase;
    private AddressSpace space;
    private int requestOffset;
    private int requestLimit;
    private int decompileTimeout;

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
        requestOffset = request.get("offset").getAsInt();
        requestLimit = request.get("limit").getAsInt();
        decompileTimeout = request.get("decompile_timeout").getAsInt();
        String op = request.get("op").getAsString();
        JsonObject out = identity();
        try {
            if (requestOffset < 0 || requestLimit <= 0 || decompileTimeout <= 0) {
                throw new IllegalArgumentException("invalid request bounds");
            }
            JsonObject result = null;
            if ("resolve".equals(op)) {
                result = resolveOp(request, out);
            } else if (FUNCTION_OPS.contains(op)) {
                Function function = singleFunction(request, out);
                if (function != null) {
                    result = switch (op) {
                        case "function" -> functionResult(function);
                        case "decompile" -> decompileResult(function, out);
                        case "disassemble" -> disassembleResult(function, out);
                        case "callers" -> edgesResult(function, false, out);
                        case "callees" -> edgesResult(function, true, out);
                        default -> null;
                    };
                }
            } else if (ADDRESS_OPS.contains(op)) {
                Address address = mappedAddress(request, out);
                if (address != null) {
                    result = switch (op) {
                        case "address" -> addressResult(address);
                        case "xrefs" -> xrefsResult(address, out);
                        case "pcode" -> pcodeResult(address, out);
                        default -> null;
                    };
                }
            } else {
                unavailable(out, "unsupported operation");
            }
            if (result != null) {
                out.addProperty("status", "present");
                out.add("result", result);
            } else if (!out.has("status")) {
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
                "executable_sha256", currentProgram.getExecutableSHA256(),
                "ghidra_version", Application.getApplicationVersion());
    }

    private JsonObject resolveOp(JsonObject request, JsonObject out) {
        List<Function> matches = resolve(request);
        String status = matches.isEmpty() ? "absent"
                : matches.size() > 1 ? "ambiguous" : "present";
        JsonArray page = page(out, matches, this::functionIdentity);
        if (page == null) return null;
        JsonObject result = new JsonObject();
        result.add("matches", page);
        if ("present".equals(status)) return result;
        out.addProperty("status", status);
        out.add("result", result);
        return null;
    }

    private Function singleFunction(JsonObject request, JsonObject out) {
        List<Function> matches = resolve(request);
        if (matches.size() == 1) return matches.get(0);
        out.addProperty("status", matches.isEmpty() ? "absent" : "ambiguous");
        out.addProperty("match_count", matches.size());
        if (!matches.isEmpty()) out.addProperty("detail", "Use resolve to enumerate matching functions.");
        return null;
    }

    private List<Function> resolve(JsonObject request) {
        JsonObject query = request.getAsJsonObject("query");
        String value = query.get("value").getAsString();
        List<Function> matches = new ArrayList<>();
        if (!"name".equals(query.get("kind").getAsString())) {
            Address entry = addressOf(value);
            Function candidate = entry == null ? null
                    : currentProgram.getFunctionManager().getFunctionAt(entry);
            if (candidate != null) matches.add(candidate);
            return matches;
        }
        String base = value;
        int split = value.lastIndexOf("::");
        if (split >= 0 && split + 2 < value.length()) base = value.substring(split + 2);
        Map<Long, Function> found = new LinkedHashMap<>();
        SymbolIterator symbols = currentProgram.getSymbolTable().getSymbols(base);
        while (symbols.hasNext()) {
            Symbol symbol = symbols.next();
            if (symbol.getSymbolType() != SymbolType.FUNCTION
                    || !(symbol.getObject() instanceof Function function)
                    || function.isExternal()) continue;
            if (!value.equals(symbol.getName()) && !value.equals(symbol.getName(true))) continue;
            found.putIfAbsent(function.getEntryPoint().getOffset(), function);
        }
        matches.addAll(found.values());
        matches.sort(Comparator.comparingLong(
                function -> function.getEntryPoint().getOffset()));
        return matches;
    }

    private JsonObject functionResult(Function function) {
        JsonObject result = functionIdentity(function);
        result.addProperty("thunk", function.isThunk());
        result.addProperty("no_body", function.getBody().isEmpty());
        JsonArray body = new JsonArray();
        for (AddressRange range : function.getBody()) {
            body.add(obj("start_rva", rva(range.getMinAddress()),
                    "end_rva", rva(range.getMaxAddress().add(1))));
        }
        result.add("body", body);
        hypothesis(function, result);
        return result;
    }

    private JsonObject decompileResult(Function function, JsonObject out) {
        String text;
        DecompInterface decompiler = new DecompInterface();
        try {
            if (!decompiler.openProgram(currentProgram)) {
                unavailable(out, "decompiler could not open the program");
                return null;
            }
            DecompileResults results = decompiler.decompileFunction(
                    function, decompileTimeout, monitor);
            if (results == null || !results.decompileCompleted()
                    || results.getDecompiledFunction() == null) {
                if (results != null && results.isTimedOut()) out.addProperty("status", "timeout");
                else unavailable(out, results == null || results.getErrorMessage() == null
                        || results.getErrorMessage().isBlank()
                        ? "decompilation failed" : results.getErrorMessage());
                return null;
            }
            text = results.getDecompiledFunction().getC();
            if (text == null) text = "";
        } finally {
            decompiler.dispose();
        }
        int total = text.codePointCount(0, text.length());
        if (requestOffset > total) {
            unavailable(out, "offset exceeds result size");
            return null;
        }
        int end = pageEnd(total);
        out.addProperty("total", total);
        out.addProperty("returned", end - requestOffset);
        JsonObject result = functionIdentity(function);
        result.addProperty("decompile_status", "success");
        result.addProperty("pseudocode", text.substring(
                text.offsetByCodePoints(0, requestOffset),
                text.offsetByCodePoints(0, end)));
        return result;
    }

    private JsonObject disassembleResult(Function function, JsonObject out) {
        List<Instruction> rows = new ArrayList<>();
        for (Instruction instruction : currentProgram.getListing()
                .getInstructions(function.getBody(), true)) rows.add(instruction);
        JsonArray page = page(out, rows, this::instructionRow);
        if (page == null) return null;
        JsonObject result = functionIdentity(function);
        result.add("instructions", page);
        return result;
    }

    private JsonObject edgesResult(Function function, boolean called, JsonObject out) {
        List<Function> rows = new ArrayList<>(called
                ? function.getCalledFunctions(monitor)
                : function.getCallingFunctions(monitor));
        rows.sort(Comparator
                .comparingLong((Function edge) -> edge.getEntryPoint().getOffset())
                .thenComparing((Function edge) -> edge.getName(true)));
        JsonArray page = page(out, rows, this::functionIdentity);
        if (page == null) return null;
        JsonObject result = functionIdentity(function);
        result.add("functions", page);
        return result;
    }

    private JsonObject addressResult(Address address) {
        MemoryBlock block = currentProgram.getMemory().getBlock(address);
        Listing listing = currentProgram.getListing();
        Instruction at = listing.getInstructionAt(address);
        Instruction within = at == null ? listing.getInstructionContaining(address) : null;
        Data data = definedData(listing, address);
        JsonObject result = obj("rva", rva(address), "block", block.getName(),
                "initialized", block.isInitialized(),
                "defined", at != null || within != null || data != null,
                "defined_kind", at != null || within != null ? "instruction"
                        : data != null ? "data" : "undefined");
        if (within != null) result.addProperty("instruction_start_rva", rva(within.getAddress()));
        if (data != null) {
            if (!data.getAddress().equals(address)) {
                result.addProperty("defined_at_rva", rva(data.getAddress()));
            }
            if (data.getDataType() != null) {
                result.addProperty("data_type", data.getDataType().getDisplayName());
            }
        }
        Symbol symbol = currentProgram.getSymbolTable().getPrimarySymbol(address);
        if (symbol != null) result.addProperty("symbol", symbol.getName());
        if (!block.isInitialized()) result.addProperty("value_kind", "uninitialized");
        else {
            String bytes = readBytes(address, block);
            result.addProperty("value_kind", bytes == null ? "unreadable" : "static_image");
            result.addProperty("static_bytes", bytes);
        }
        return result;
    }

    private JsonObject xrefsResult(Address address, JsonObject out) {
        List<Reference> rows = new ArrayList<>();
        ReferenceIterator references = currentProgram.getReferenceManager()
                .getReferencesTo(address);
        while (references.hasNext()) rows.add(references.next());
        JsonArray page = page(out, sortedReferences(rows), this::reference);
        if (page == null) return null;
        JsonObject result = obj("rva", rva(address));
        result.add("references", page);
        return result;
    }

    private JsonObject pcodeResult(Address address, JsonObject out) {
        Instruction instruction = currentProgram.getListing().getInstructionAt(address);
        if (instruction == null) {
            unavailable(out, "no instruction starts at the requested address");
            return null;
        }
        List<PcodeOp> rows = new ArrayList<>();
        PcodeOp[] operations = instruction.getPcode();
        if (operations != null) rows.addAll(Arrays.asList(operations));
        JsonArray page = page(out, rows, this::pcodeRow);
        if (page == null) return null;
        JsonObject result = obj("rva", rva(address),
                "mnemonic", instruction.getMnemonicString(),
                "text", instruction.toString());
        result.add("pcode", page);
        return result;
    }

    private JsonObject functionIdentity(Function function) {
        JsonObject row = obj("name", function.getName(),
                "external", function.isExternal());
        if (function.isExternal()) row.addProperty("qualified_name", function.getName(true));
        else row.addProperty("entry_rva", rva(function.getEntryPoint()));
        return row;
    }

    private JsonObject instructionRow(Instruction instruction) {
        String bytes = null;
        try {
            bytes = HexFormat.of().formatHex(instruction.getBytes());
        } catch (MemoryAccessException exception) {
            bytes = null;
        }
        JsonObject row = obj("rva", rva(instruction.getAddress()), "bytes", bytes,
                "mnemonic", instruction.getMnemonicString(),
                "text", instruction.toString());
        Reference[] raw = instruction.getReferencesFrom();
        row.add("references", referenceArray(raw == null ? List.of() : Arrays.asList(raw)));
        return row;
    }

    private JsonArray referenceArray(Collection<Reference> references) {
        JsonArray array = new JsonArray();
        for (Reference reference : sortedReferences(references)) array.add(reference(reference));
        return array;
    }

    private List<Reference> sortedReferences(Collection<Reference> references) {
        List<Reference> rows = new ArrayList<>();
        for (Reference reference : references) if (reference != null) rows.add(reference);
        rows.sort(Comparator
                .comparing((Reference ref) -> ref.getFromAddress().getAddressSpace().getName())
                .thenComparingLong(ref -> ref.getFromAddress().getOffset())
                .thenComparing((Reference ref) -> ref.getReferenceType().getName())
                .thenComparingInt(Reference::getOperandIndex)
                .thenComparing((Reference ref) -> ref.getToAddress() == null ? ""
                        : ref.getToAddress().getAddressSpace().getName())
                .thenComparingLong(ref -> ref.getToAddress() == null
                        ? Long.MIN_VALUE : ref.getToAddress().getOffset()));
        return rows;
    }

    private JsonObject reference(Reference reference) {
        JsonObject row = obj("type", reference.getReferenceType().getName(),
                "operand_index", reference.getOperandIndex());
        Address from = reference.getFromAddress();
        putAddress(row, "from", from);
        putAddress(row, "to", reference.getToAddress());
        Function caller = from == null ? null
                : currentProgram.getFunctionManager().getFunctionContaining(from);
        if (caller != null && !caller.isExternal()) {
            row.addProperty("from_function_rva", rva(caller.getEntryPoint()));
            row.addProperty("from_function", caller.getName());
        }
        return row;
    }

    private void putAddress(JsonObject row, String prefix, Address address) {
        String asRva = rva(address);
        if (asRva != null) row.addProperty(prefix + "_rva", asRva);
        else if (address != null) {
            row.addProperty(prefix + "_address", address.getOffset());
            row.addProperty(prefix + "_space", address.getAddressSpace().getName());
        }
    }

    private JsonObject pcodeRow(PcodeOp operation) {
        JsonObject row = obj("mnemonic", operation.getMnemonic());
        if (operation.getOutput() != null) row.add("output", varnode(operation.getOutput()));
        JsonArray inputs = new JsonArray();
        for (Varnode input : operation.getInputs()) inputs.add(varnode(input));
        row.add("inputs", inputs);
        return row;
    }

    private JsonObject varnode(Varnode node) {
        Address address = node.getAddress();
        JsonObject row = obj("space", address.getAddressSpace().getName(),
                "offset", address.getOffset(), "size", node.getSize());
        String asRva = rva(address);
        if (node.isAddress() && asRva != null) row.addProperty("rva", asRva);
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
                        : function.getReturnType().getDisplayName(), "parameters", parameters));
    }

    private Address mappedAddress(JsonObject request, JsonObject out) {
        Address address = addressOf(request.getAsJsonObject("query")
                .get("value").getAsString());
        if (address == null) { unavailable(out, "invalid address"); return null; }
        if (currentProgram.getMemory().getBlock(address) == null) {
            out.addProperty("status", "unmapped");
            return null;
        }
        return address;
    }

    private Address addressOf(String text) {
        try {
            if (!text.startsWith("0x")) return null;
            return space.getAddress(Math.addExact(
                    imageBase, Long.parseUnsignedLong(text.substring(2), 16)));
        } catch (RuntimeException exception) {
            return null;
        }
    }

    private String rva(Address address) {
        if (address == null || !address.isMemoryAddress()
                || !address.getAddressSpace().equals(space)) return null;
        long offset = address.getOffset() - imageBase;
        return offset < 0 ? null : String.format("0x%x", offset);
    }

    private Data definedData(Listing listing, Address address) {
        Data at = listing.getDefinedDataAt(address);
        if (at != null) return at;
        Data containing = listing.getDataContaining(address);
        return containing == null ? null : listing.getDefinedDataAt(containing.getAddress());
    }

    private String readBytes(Address address, MemoryBlock block) {
        int count = (int) Math.min(16, Math.max(block.getEnd().subtract(address) + 1, 0));
        if (count == 0) return null;
        byte[] buffer = new byte[count];
        try {
            int read = currentProgram.getMemory().getBytes(address, buffer);
            return read == count ? HexFormat.of().formatHex(buffer) : null;
        } catch (MemoryAccessException exception) {
            return null;
        }
    }

    private <T> JsonArray page(JsonObject out, List<T> rows,
                               java.util.function.Function<T, JsonObject> mapper) {
        int total = rows.size();
        if (requestOffset > total) {
            unavailable(out, "offset exceeds result size");
            return null;
        }
        int count = pageEnd(total) - requestOffset;
        out.addProperty("total", total);
        out.addProperty("returned", count);
        JsonArray array = new JsonArray();
        for (int index = requestOffset; index < requestOffset + count; index++) {
            array.add(mapper.apply(rows.get(index)));
        }
        return array;
    }

    private int pageEnd(int total) {
        return requestOffset + Math.min(requestLimit, total - requestOffset);
    }

    private static JsonObject obj(Object... pairs) {
        JsonObject out = new JsonObject();
        for (int index = 0; index < pairs.length; index += 2) {
            String key = (String) pairs[index];
            Object value = pairs[index + 1];
            if (value == null) out.add(key, JsonNull.INSTANCE);
            else if (value instanceof JsonElement element) out.add(key, element);
            else if (value instanceof Number number) out.addProperty(key, number);
            else if (value instanceof Boolean bool) out.addProperty(key, bool);
            else out.addProperty(key, value.toString());
        }
        return out;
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
