// Bounded P-code execution of one original function or instruction window.
// Headless must pass -noanalysis -readOnly. The result is an
// emulated-original observation: it is not a native execution or live evidence.
// Request shape, the supported register domain and the bounds are admitted by
// tools.research; this script validates only what it maps, executes and observes.
//@category EU4.RE
import com.google.gson.*;
import ghidra.app.emulator.EmulatorHelper;
import ghidra.app.emulator.MemoryAccessFilter;
import ghidra.app.script.GhidraScript;
import ghidra.framework.Application;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressRange;
import ghidra.program.model.address.AddressSpace;
import ghidra.program.model.listing.Function;
import ghidra.program.model.mem.MemoryBlock;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

public class EmulateFunction extends GhidraScript {

    private static final Set<String> REGISTERS = Set.of(
            "RAX", "RBX", "RCX", "RDX", "RSI", "RDI", "RBP",
            "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15");
    private static final int MAX_REGION = 0x10000;
    private static final long STACK_RESERVE = 0x2000;
    private static final int MAX_VIOLATIONS = 16;
    private static final HexFormat HEX = HexFormat.of();
    private long imageBase;

    private static final class Region {
        final Address address;
        final int size;
        final byte[] bytes;
        final String access;
        byte[] pre;
        byte[] post;

        Region(Address address, byte[] bytes, String access) {
            this.address = address;
            this.size = bytes.length;
            this.bytes = bytes;
            this.access = access;
        }
    }

    private static final class AccessLog extends MemoryAccessFilter {
        final String spaceName;
        final List<long[]> code;
        final List<long[]> stack;
        final List<Region> regions;
        boolean armed;
        long undeclared;
        long executableWrites;
        final JsonArray violations = new JsonArray();

        AccessLog(String spaceName, List<long[]> code, List<long[]> stack,
                  List<Region> regions) {
            this.spaceName = spaceName;
            this.code = code;
            this.stack = stack;
            this.regions = regions;
        }

        @Override
        protected void processRead(AddressSpace space, long offset, int size, byte[] bytes) {
            record(false, space, offset, size);
        }

        @Override
        protected void processWrite(AddressSpace space, long offset, int size, byte[] bytes) {
            record(true, space, offset, size);
        }

        private void record(boolean write, AddressSpace space, long offset, int size) {
            if (!armed || space == null || !spaceName.equals(space.getName())) return;
            if (coveredBy(code, offset, size)) {
                if (write) violation(write, "executable_write", offset, size);
                return;
            }
            if (coveredBy(stack, offset, size)) return;
            for (Region region : regions) {
                long start = region.address.getOffset();
                if (offset < start || offset + size > start + region.size) continue;
                if (write ? "read".equals(region.access) : "write".equals(region.access)) {
                    break;
                }
                return;
            }
            violation(write, "undeclared", offset, size);
        }

        private void violation(boolean write, String classification, long offset, int size) {
            if ("undeclared".equals(classification)) {
                undeclared++;
            } else {
                executableWrites++;
            }
            if (violations.size() >= MAX_VIOLATIONS) return;
            JsonObject item = new JsonObject();
            item.addProperty("kind", write ? "write" : "read");
            item.addProperty("classification", classification);
            item.addProperty("address", hex(offset));
            item.addProperty("size", size);
            violations.add(item);
        }
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        if (args.length < 2) {
            throw new IllegalArgumentException(
                    "usage: EmulateFunction.java <request.json> <response.json>");
        }
        JsonObject request = JsonParser.parseString(
                Files.readString(Path.of(args[0]))).getAsJsonObject();
        imageBase = currentProgram.getImageBase().getOffset();
        JsonObject out = identity();
        try {
            JsonObject result = emulate(request);
            out.addProperty("status", result.get("status").getAsString());
            out.add("result", result);
        } catch (IllegalArgumentException exception) {
            out.addProperty("status", "invalid_request");
            out.addProperty("detail", exception.getMessage());
        } catch (Exception exception) {
            out.addProperty("status", "unavailable");
            out.addProperty("detail", exception.toString());
        }
        Files.writeString(Path.of(args[1]), out.toString(), StandardCharsets.UTF_8);
    }

    private JsonObject identity() {
        return obj("program_name", currentProgram.getName(),
                "image_base", imageBase,
                "executable_sha256", currentProgram.getExecutableSHA256(),
                "ghidra_version", Application.getApplicationVersion());
    }

    private JsonObject functionBody(JsonObject request) {
        try {
            Address entry = toAddr(imageBase + rva(request, "entry_rva"));
            Function function = currentProgram.getFunctionManager().getFunctionAt(entry);
            if (function == null) return obj("status", "absent");
            JsonArray body = new JsonArray();
            for (AddressRange range : function.getBody()) {
                body.add(obj("start_rva", hex(range.getMinAddress().getOffset() - imageBase),
                        "end_rva", hex(range.getMaxAddress().getOffset() + 1 - imageBase)));
            }
            return obj("status", "present", "result", obj(
                    "name", function.getName(),
                    "entry_rva", hex(function.getEntryPoint().getOffset() - imageBase),
                    "body", body));
        } catch (Exception exception) {
            return obj("status", "unavailable", "detail", exception.getMessage() == null
                    ? exception.getClass().getSimpleName() : exception.getMessage());
        }
    }

    private JsonObject emulate(JsonObject request) throws Exception {
        long entryRva = rva(request, "entry_rva");
        long endRva = rva(request, "end_rva");
        Address entry = toAddr(imageBase + entryRva);
        Address end = toAddr(imageBase + endRva);
        if (!executable(entry) || !executable(end)) {
            throw new IllegalArgumentException("the declared window is not executable");
        }
        JsonObject witness = null;
        if (request.has("original")) {
            JsonObject original = request.getAsJsonObject("original");
            JsonObject lookup = functionBody(request);
            if (!"present".equals(lookup.get("status").getAsString())) {
                throw new IllegalArgumentException(
                        "the original function at " + hex(entryRva) + " is not resolved: "
                                + lookup.get("status").getAsString());
            }
            JsonObject resolved = lookup.getAsJsonObject("result");
            if (!original.get("name").getAsString().equals(resolved.get("name").getAsString())) {
                throw new IllegalArgumentException(
                        "the declared original function identity does not match the resolved function");
            }
            if (!hex(entryRva).equals(resolved.get("entry_rva").getAsString())) {
                throw new IllegalArgumentException(
                        "the resolved original function does not match the declared entry");
            }
            JsonArray body = resolved.getAsJsonArray("body");
            if (body == null || body.size() == 0) {
                throw new IllegalArgumentException("the resolved original function has no body");
            }
            boolean inside = false;
            boolean exact = body.size() == 1;
            for (JsonElement element : body) {
                JsonObject range = element.getAsJsonObject();
                long start = rva(range, "start_rva");
                long stop = rva(range, "end_rva");
                if (start <= entryRva && endRva <= stop) inside = true;
                if (start != entryRva || stop != endRva) exact = false;
            }
            if (!inside) {
                throw new IllegalArgumentException(
                        "the declared window is not inside the resolved original function");
            }
            boolean functionScope = "function".equals(original.get("scope").getAsString());
            if (functionScope && (!"function_invocation".equals(request.get("scope").getAsString())
                    || !exact)) {
                throw new IllegalArgumentException(
                        "the declared window is not the whole resolved function");
            }
            if (!functionScope && !"instruction_window".equals(
                    request.get("scope").getAsString())) {
                throw new IllegalArgumentException(
                        "an instruction-window comparison cannot use the function_invocation emulation scope");
            }
            witness = resolved;
        }
        boolean invocation = "function_invocation".equals(
                request.get("scope").getAsString());
        long sentinel = 0;
        if (invocation) {
            Address returned = toAddr(imageBase + rva(request, "return_rva"));
            if (!executable(returned)
                    || (returned.getOffset() >= entry.getOffset()
                        && returned.getOffset() < end.getOffset())) {
                throw new IllegalArgumentException(
                        "return_rva must be executable and outside the instruction window");
            }
            sentinel = returned.getOffset();
        }
        int maxSteps = request.get("max_steps").getAsInt();
        List<Region> regions = regions(request);
        MemoryBlock block = selectBlock(regions);
        AddressSpace dataSpace = block.getStart().getAddressSpace();
        long highest = Math.max(block.getStart().getOffset() + 0x1000, entry.getOffset());
        for (Region region : regions) {
            highest = Math.max(highest, region.address.getOffset() + region.size);
        }
        long stackBase = align(highest, 16);
        long stackTop = stackBase + STACK_RESERVE;
        if (stackTop > block.getEnd().getOffset() + 1) {
            throw new IllegalArgumentException("the writable block cannot hold the experiment stack");
        }
        for (Region region : regions) {
            long regionEnd = region.address.getOffset() + region.size;
            if (regionEnd > stackBase && region.address.getOffset() < stackTop) {
                throw new IllegalArgumentException("a declared region overlaps the experiment stack");
            }
            if (regionEnd > entry.getOffset() && region.address.getOffset() < end.getOffset()) {
                throw new IllegalArgumentException("a declared region overlaps the instruction window");
            }
        }
        Address stack = toAddr(stackBase);
        Address rsp = toAddr(stackTop - 8);
        long entryRsp = rsp.getOffset();
        int stackSize = (int) (stackTop - stackBase);
        Map<String, BigInteger> requested = registers(request);
        List<long[]> code = new ArrayList<>();
        for (MemoryBlock executableBlock : currentProgram.getMemory().getBlocks()) {
            if (executableBlock.isExecute()) {
                code.add(new long[] {executableBlock.getStart().getOffset(),
                                     executableBlock.getEnd().getOffset() + 1});
            }
        }
        AccessLog log = new AccessLog(dataSpace.getName(), code,
                List.of(new long[] {stackBase, stackTop}), regions);
        EmulatorHelper emulator = new EmulatorHelper(currentProgram);
        String termination;
        int executed = 0;
        String detail = null;
        JsonObject initialRegisters;
        JsonObject finalRegisters;
        long exitRsp = -1;
        try {
            for (Region region : regions) {
                emulator.writeMemory(region.address, region.bytes);
            }
            byte[] stackBytes = new byte[stackSize];
            Arrays.fill(stackBytes, (byte) 0xCC);
            emulator.writeMemory(stack, stackBytes);
            /* The engine sentinel distinguishes a normal return inside the
               window from sequential window completion. A function-invocation
               experiment carries the declared caller return address instead. */
            emulator.writeMemoryValue(rsp, 8, sentinel);
            for (String name : REGISTERS) {
                emulator.writeRegister(name, BigInteger.ZERO);
            }
            emulator.writeRegister("RSP", rsp.getOffset());
            for (Map.Entry<String, BigInteger> item : requested.entrySet()) {
                emulator.writeRegister(item.getKey(), item.getValue());
            }
            emulator.writeRegister(emulator.getPCRegister(), entry.getOffset());
            for (Region region : regions) {
                region.pre = emulator.readMemory(region.address, region.size);
            }
            emulator.getEmulator().addMemoryAccessFilter(log);
            initialRegisters = registerSnapshot(emulator);
            log.armed = true;
            while (true) {
                Address pc = emulator.getExecutionAddress();
                /* The return sentinel is decided before window completion: a
                   declared caller return equal to end_rva is still a return. */
                if (pc.getOffset() == sentinel && !pc.equals(entry)) {
                    termination = "return";
                    break;
                }
                if (pc.equals(end)) {
                    termination = "boundary";
                    break;
                }
                if (pc.getOffset() < entry.getOffset() || pc.getOffset() >= end.getOffset()) {
                    termination = "unsupported_control_flow";
                    detail = "control flow left the declared window at " + pc;
                    break;
                }
                if (executed >= maxSteps) {
                    termination = "step_limit";
                    break;
                }
                if (!emulator.step(monitor)) {
                    termination = "memory_fault";
                    detail = emulator.getLastError();
                    break;
                }
                executed++;
            }
            log.armed = false;
            finalRegisters = registerSnapshot(emulator);
            for (Region region : regions) {
                region.post = emulator.readMemory(region.address, region.size);
            }
            try {
                BigInteger value = emulator.readRegister("RSP");
                if (value != null) exitRsp = value.longValue();
            } catch (Exception exception) {
                exitRsp = -1;
            }
        } finally {
            emulator.dispose();
        }
        String status;
        if (invocation) {
            if (!"return".equals(termination) || exitRsp != entryRsp + 8) {
                status = "unsupported";
                detail = "the function did not complete a normal return with the declared stack";
            } else {
                status = "completed";
            }
        } else {
            status = switch (termination) {
                case "boundary", "return" -> "completed";
                case "step_limit" -> "step_limit";
                case "unsupported_control_flow" -> "unsupported";
                default -> "execution_error";
            };
        }
        if (log.executableWrites > 0) {
            status = "unsupported";
            detail = "the function wrote executable memory";
        } else if (log.undeclared > 0 && "completed".equals(status)) {
            status = "unsupported";
            detail = "the function accessed memory outside the declared experimental regions";
        }
        JsonObject result = obj(
                "scope", invocation ? "function_invocation" : "instruction_window",
                "entry_rva", hex(entryRva), "end_rva", hex(endRva),
                "max_steps", maxSteps, "executed_instructions", executed,
                "termination", termination,
                "completion", invocation
                        ? ("completed".equals(status) ? "function_invocation" : "incomplete")
                        : "instruction_window",
                "normal_return", "return".equals(termination),
                "return_pc", "return".equals(termination) ? hex(sentinel) : null,
                "entry_rsp", hex(entryRsp), "exit_rsp", exitRsp >= 0 ? hex(exitRsp) : null,
                "status", status,
                "tool", obj("name", "ghidra-pcode-emulator"),
                "access", obj("undeclared", log.undeclared,
                              "executable_writes", log.executableWrites),
                "violations", log.violations);
        JsonArray regionResults = new JsonArray();
        for (Region region : regions) {
            regionResults.add(obj("address", hex(region.address.getOffset()),
                    "size", region.size, "access", region.access,
                    "pre", HEX.formatHex(region.pre), "post", HEX.formatHex(region.post)));
        }
        result.add("regions", regionResults);
        result.add("initial_registers", initialRegisters);
        result.add("registers", finalRegisters);
        if (witness != null) {
            result.add("function", witness);
        }
        result.add("supported", obj("registers", new TreeSet<>(REGISTERS),
                "engine_registers", List.of("RSP", "RIP"),
                "excluded_state", List.of("RFLAGS", "XMM"),
                "processor_state", "emulator-established zero; original initial state not established",
                "equivalence", "conditional on the declared experiment state"));
        JsonArray unsupported = new JsonArray();
        if (!"completed".equals(status)) unsupported.add(detail == null ? termination : detail);
        if (log.undeclared > 0) unsupported.add("undeclared memory access");
        if (log.executableWrites > 0) unsupported.add("write to executable memory");
        result.add("unsupported", unsupported);
        return result;
    }

    private static boolean coveredBy(List<long[]> ranges, long offset, int size) {
        for (long[] range : ranges) {
            if (offset >= range[0] && offset + size <= range[1]) return true;
        }
        return false;
    }

    private List<Region> regions(JsonObject request) {
        List<Region> regions = new ArrayList<>();
        if (request.has("regions")) {
            for (JsonElement element : request.getAsJsonArray("regions")) {
                JsonObject record = element.getAsJsonObject();
                Address address = toAddr(Long.parseLong(
                        record.get("address").getAsString().trim().substring(2), 16));
                byte[] bytes;
                if (record.has("bytes")) {
                    bytes = HEX.parseHex(record.get("bytes").getAsString().trim());
                } else {
                    bytes = new byte[record.get("size").getAsInt()];
                    Arrays.fill(bytes, (byte) record.get("fill").getAsInt());
                }
                MemoryBlock block = currentProgram.getMemory().getBlock(address);
                if (block == null || !block.isWrite() || bytes.length > MAX_REGION
                        || address.getOffset() + bytes.length > block.getEnd().getOffset() + 1) {
                    throw new IllegalArgumentException(
                            "a declared region is not inside one writable memory block");
                }
                regions.add(new Region(address, bytes,
                        record.get("access").getAsString()));
            }
        }
        regions.sort(Comparator.comparingLong(item -> item.address.getOffset()));
        for (int index = 1; index < regions.size(); index++) {
            Region previous = regions.get(index - 1);
            if (previous.address.getOffset() + previous.size
                    > regions.get(index).address.getOffset()) {
                throw new IllegalArgumentException("declared regions overlap");
            }
        }
        return regions;
    }

    private MemoryBlock selectBlock(List<Region> regions) {
        if (!regions.isEmpty()) {
            MemoryBlock block = currentProgram.getMemory().getBlock(regions.get(0).address);
            for (Region region : regions) {
                if (currentProgram.getMemory().getBlock(region.address) != block) {
                    throw new IllegalArgumentException(
                            "all declared regions must be in one writable memory block");
                }
            }
            return block;
        }
        MemoryBlock selected = null;
        for (MemoryBlock block : currentProgram.getMemory().getBlocks()) {
            if (!block.isWrite() || block.getSize() < STACK_RESERVE + 0x1000) continue;
            if (selected == null || block.getSize() > selected.getSize()) selected = block;
        }
        if (selected == null) {
            throw new IllegalArgumentException("no writable memory block can hold the experiment");
        }
        return selected;
    }

    private JsonObject registerSnapshot(EmulatorHelper emulator) {
        JsonObject registers = new JsonObject();
        for (String name : REGISTERS) {
            registers.addProperty(name, hexValue(emulator, name));
        }
        registers.addProperty("RSP", hexValue(emulator, "RSP"));
        registers.addProperty("RIP", hexValue(emulator, "RIP"));
        return registers;
    }

    private String hexValue(EmulatorHelper emulator, String name) {
        try {
            BigInteger value = emulator.readRegister(name);
            return value == null ? null : "0x" + value.toString(16);
        } catch (Exception exception) {
            return null;
        }
    }

    private static Map<String, BigInteger> registers(JsonObject request) {
        Map<String, BigInteger> values = new LinkedHashMap<>();
        if (!request.has("registers")) return values;
        for (Map.Entry<String, JsonElement> item
                : request.getAsJsonObject("registers").entrySet()) {
            values.put(item.getKey(), item.getValue().getAsBigInteger());
        }
        return values;
    }

    private boolean executable(Address address) {
        MemoryBlock block = currentProgram.getMemory().getBlock(address);
        return block != null && block.isExecute();
    }

    private static long rva(JsonObject request, String key) {
        String text = request.get(key).getAsString().trim();
        return Long.parseLong(text.substring(2), 16);
    }

    private static long align(long value, long alignment) {
        return (value + alignment - 1) / alignment * alignment;
    }

    private static String hex(long value) {
        return "0x" + Long.toHexString(value);
    }

    private static JsonObject obj(Object... pairs) {
        JsonObject object = new JsonObject();
        for (int index = 0; index < pairs.length; index += 2) {
            object.add(String.valueOf(pairs[index]), JsonParser.parseString(
                    new Gson().toJson(pairs[index + 1])));
        }
        return object;
    }
}
